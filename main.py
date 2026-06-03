from __future__ import annotations

import argparse
import json
import logging
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from app_paths import app_dir, config_path, data_dir
from contador import ContadorEntrada
from detector import PersonDetector
from envio_nuvem import EnvioNuvem
from logging_utils import configurar_logging
from persistencia import GravadorCSV
from status_utils import agora_iso, escrever_status
from tracker import CentroidKalmanTracker
from video_stream import RTSPVideoStream


BASE_DIR = app_dir()
DATA_DIR = data_dir()
CONFIG_PATH = config_path()
WINDOW_NAME = "Contador de FluxoV2"


def carregar_config() -> dict:
    with CONFIG_PATH.open("r", encoding="utf-8") as arquivo:
        return json.load(arquivo)


def carregar_proximo_id(state_path: Path, data_atual: str) -> int:
    if not state_path.exists():
        return 0

    try:
        with state_path.open("r", encoding="utf-8") as arquivo:
            state = json.load(arquivo)
        if state.get("data") != data_atual:
            return 0
        return int(state.get("next_id", 0))
    except (OSError, ValueError, json.JSONDecodeError):
        logging.getLogger("main").warning("Nao foi possivel ler estado de IDs. Iniciando em 0.")
        return 0


def salvar_proximo_id(state_path: Path, next_id: int, data_atual: str) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    with state_path.open("w", encoding="utf-8") as arquivo:
        json.dump({"data": data_atual, "next_id": next_id}, arquivo, indent=2)


def configurar_logs() -> None:
    configurar_logging("main", "contador.log")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Contador de FluxoV2")
    parser.add_argument("--no-preview", action="store_true", help="Executa sem janela OpenCV.")
    parser.add_argument("--preview", action="store_true", help="Forca execucao com janela OpenCV.")
    return parser.parse_args()


def ajustar_visualizacao(frame, config: dict):
    scale = float(config.get("display_scale", 1.0))
    max_width = int(config.get("display_max_width", 0) or 0)
    max_height = int(config.get("display_max_height", 0) or 0)

    if max_width > 0 and max_height > 0:
        height, width = frame.shape[:2]
        fit_scale = min(max_width / width, max_height / height, 1.0)
        scale *= fit_scale

    if scale == 1.0:
        return frame

    return cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)


def preparar_frame_movimento(frame, roi_polygon: list[list[int]], analysis_width: int):
    height, width = frame.shape[:2]
    xs = [point[0] for point in roi_polygon]
    ys = [point[1] for point in roi_polygon]
    x1, y1 = max(0, min(xs)), max(0, min(ys))
    x2, y2 = min(width, max(xs)), min(height, max(ys))
    if x2 <= x1 or y2 <= y1:
        return None

    crop = frame[y1:y2, x1:x2]
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    scale = 1.0
    if analysis_width > 0 and gray.shape[1] > analysis_width:
        scale = analysis_width / gray.shape[1]
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

    shifted_polygon = np.array(
        [[int((x - x1) * scale), int((y - y1) * scale)] for x, y in roi_polygon],
        dtype=np.int32,
    )
    mask = np.zeros_like(gray)
    cv2.fillPoly(mask, [shifted_polygon], 255)
    gray = cv2.bitwise_and(gray, gray, mask=mask)
    return cv2.GaussianBlur(gray, (5, 5), 0)


def detectar_movimento(frame_anterior, frame_atual, threshold: int, min_changed_pixels: int) -> bool:
    if frame_anterior is None or frame_atual is None:
        return False

    diff = cv2.absdiff(frame_anterior, frame_atual)
    _, binary = cv2.threshold(diff, threshold, 255, cv2.THRESH_BINARY)
    changed_pixels = cv2.countNonZero(binary)
    return changed_pixels >= min_changed_pixels


def publicar_status(
    *,
    processo: str,
    camera_conectada: bool,
    mensagem: str,
    total_hoje: int,
    ultimo_frame_em: str | None = None,
    ultimo_erro: str | None = None,
    reconnects: int = 0,
) -> None:
    escrever_status(
        {
            "processo": processo,
            "camera_conectada": camera_conectada,
            "mensagem": mensagem,
            "total_hoje": total_hoje,
            "ultimo_frame_em": ultimo_frame_em,
            "ultimo_erro": ultimo_erro,
            "reconnects": reconnects,
        }
    )


def main(show_preview: bool = True) -> None:
    configurar_logs()
    logger = logging.getLogger("main")
    config = carregar_config()

    csv_path = DATA_DIR / config["csv_path"]
    gravador_csv = GravadorCSV(csv_path)
    data_atual = datetime.now().strftime("%Y-%m-%d")
    total_inicial_dia = gravador_csv.contar_entradas_por_data(data_atual)
    logger.info("Entradas ja registradas hoje (%s): %s", data_atual, total_inicial_dia)
    publicar_status(
        processo="iniciando",
        camera_conectada=False,
        mensagem="Iniciando contador",
        total_hoje=total_inicial_dia,
    )
    contador_config = config["counting"]
    detection_crop_config = config.get("detection_roi_crop", {})
    motion_config = config.get("motion_trigger", {})

    detector = PersonDetector(
        model_path=str(BASE_DIR / config["model_path"]),
        confidence_threshold=config["confidence_threshold"],
        person_class_id=config["person_class_id"],
        detection_filter=config.get("detection_filter"),
        crop_polygon=contador_config["roi_polygon"] if detection_crop_config.get("enabled", False) else None,
        crop_rect=detection_crop_config.get("rect") if detection_crop_config.get("mode") == "manual" else None,
        crop_margin=int(detection_crop_config.get("margin", 0)),
        model_imgsz=int(config.get("model_imgsz", 416)),
        torch_threads=int(config.get("torch_threads", 0) or 0),
        torch_interop_threads=int(config.get("torch_interop_threads", 0) or 0),
    )

    tracker_config = config["tracker"]
    tracker_state_path = DATA_DIR / tracker_config.get("state_path", "estado_tracker.json")
    tracker = CentroidKalmanTracker(
        max_lost_frames=tracker_config["max_lost_frames"],
        iou_threshold=tracker_config["iou_threshold"],
        min_hits=tracker_config["min_hits"],
        start_id=carregar_proximo_id(tracker_state_path, data_atual),
    )
    ultimo_next_id_salvo = tracker.next_id
    logger.info("Proximo ID inicial: %s", tracker.next_id)

    contador = ContadorEntrada(
        roi_polygon=contador_config["roi_polygon"],
        top_zone_y=contador_config["top_zone_y"],
        entry_line_y=contador_config["entry_line_y"],
        top_line=contador_config.get("top_line"),
        entry_line=contador_config.get("entry_line"),
        min_downward_displacement=contador_config["min_downward_displacement"],
        max_horizontal_ratio=contador_config["max_horizontal_ratio"],
        internal_start_block_margin=contador_config.get("internal_start_block_margin", 160),
        gravador_csv=gravador_csv,
        envio_nuvem=EnvioNuvem(enabled=config.get("cloud_upload_enabled", False)),
        salvar_imagens=bool(config.get("save_entry_images", True)),
        diretorio_imagens=DATA_DIR / config.get("entry_images_dir", "capturas_entradas"),
        salvar_frame_completo=bool(config.get("save_full_frame_on_entry", True)),
        total_inicial=total_inicial_dia,
    )

    stream = RTSPVideoStream(
        rtsp_url=config["rtsp_url"],
        reconnect_delay_seconds=config["reconnect_delay_seconds"],
        buffer_size=config["capture_buffer_size"],
        frame_width=config.get("frame_width"),
        frame_height=config.get("frame_height"),
    ).start()

    if show_preview:
        cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(WINDOW_NAME, int(config.get("display_max_width", 1280)), int(config.get("display_max_height", 720)))

    logger.info("Sistema iniciado%s.", " com preview. Pressione 'q' para encerrar" if show_preview else " sem preview")
    ultimo_frame_processado = -1
    ultimo_frame_status_em = None
    ultimo_status_publicado = 0.0
    frame_movimento_anterior = None
    movimento_ativo_ate = 0.0
    tracks = []
    try:
        while True:
            frame, frame_id = stream.read()
            agora = time.monotonic()
            if frame is None:
                if agora - ultimo_status_publicado >= 2.0:
                    publicar_status(
                        processo="running",
                        camera_conectada=False,
                        mensagem="Reconectando RTSP",
                        total_hoje=contador.total_entradas,
                        ultimo_frame_em=ultimo_frame_status_em,
                        ultimo_erro=stream.status.last_error,
                        reconnects=stream.status.reconnects,
                    )
                    ultimo_status_publicado = agora
                time.sleep(0.05)
                continue

            if frame_id == ultimo_frame_processado:
                if agora - ultimo_status_publicado >= 2.0:
                    publicar_status(
                        processo="running",
                        camera_conectada=stream.status.connected,
                        mensagem="Aguardando novo frame" if stream.status.connected else "Reconectando RTSP",
                        total_hoje=contador.total_entradas,
                        ultimo_frame_em=ultimo_frame_status_em,
                        ultimo_erro=stream.status.last_error,
                        reconnects=stream.status.reconnects,
                    )
                    ultimo_status_publicado = agora
                time.sleep(0.1)
                continue
            ultimo_frame_processado = frame_id
            ultimo_frame_status_em = agora_iso()

            if agora - ultimo_status_publicado >= 2.0:
                publicar_status(
                    processo="running",
                    camera_conectada=stream.status.connected,
                    mensagem="Camera conectada" if stream.status.connected else "Reconectando RTSP",
                    total_hoje=contador.total_entradas,
                    ultimo_frame_em=ultimo_frame_status_em,
                    ultimo_erro=stream.status.last_error,
                    reconnects=stream.status.reconnects,
                )
                ultimo_status_publicado = agora

            deve_processar_yolo = True
            if motion_config.get("enabled", False):
                frame_movimento_atual = preparar_frame_movimento(
                    frame,
                    contador_config["roi_polygon"],
                    int(motion_config.get("analysis_width", 360)),
                )
                if detectar_movimento(
                    frame_movimento_anterior,
                    frame_movimento_atual,
                    int(motion_config.get("threshold", 25)),
                    int(motion_config.get("min_changed_pixels", 1200)),
                ):
                    movimento_ativo_ate = agora + float(motion_config.get("active_seconds", 2.0))

                frame_movimento_anterior = frame_movimento_atual
                deve_processar_yolo = agora <= movimento_ativo_ate

            if deve_processar_yolo:
                detections = detector.detect(frame)
                tracks = tracker.update(detections)
                if tracker.next_id != ultimo_next_id_salvo:
                    salvar_proximo_id(tracker_state_path, tracker.next_id, data_atual)
                    ultimo_next_id_salvo = tracker.next_id

                contador.update(tracks, frame)
            else:
                tracks = []

            if show_preview:
                contador.draw_overlay(frame, tracks)
                crop_rect = detector.get_crop_rect(frame.shape)
                if crop_rect is not None:
                    x1, y1, x2, y2 = crop_rect
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 0, 255), 2)
                    cv2.putText(
                        frame,
                        "Area IA YOLO",
                        (x1 + 12, max(24, y1 - 10)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        (255, 0, 255),
                        2,
                    )

                cv2.putText(
                    frame,
                    "RTSP conectado" if stream.status.connected else "Reconectando RTSP...",
                    (24, frame.shape[0] - 24),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (0, 255, 0) if stream.status.connected else (0, 180, 255),
                    2,
                )

                display_frame = ajustar_visualizacao(frame, config)
                cv2.imshow(WINDOW_NAME, display_frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
            if motion_config.get("enabled", False) and not deve_processar_yolo:
                time.sleep(float(motion_config.get("idle_sleep_seconds", 0.08)))
    finally:
        logger.info("Encerrando sistema...")
        publicar_status(
            processo="stopped",
            camera_conectada=False,
            mensagem="Contador encerrado",
            total_hoje=contador.total_entradas,
            ultimo_frame_em=ultimo_frame_status_em,
            ultimo_erro=stream.status.last_error,
            reconnects=stream.status.reconnects,
        )
        salvar_proximo_id(tracker_state_path, tracker.next_id, data_atual)
        stream.stop()
        if show_preview:
            cv2.destroyAllWindows()


if __name__ == "__main__":
    args = parse_args()
    config = carregar_config()
    config_show_preview = bool(config.get("app", {}).get("show_preview", True))
    show_preview = config_show_preview
    if args.no_preview:
        show_preview = False
    if args.preview:
        show_preview = True
    main(show_preview=show_preview)
