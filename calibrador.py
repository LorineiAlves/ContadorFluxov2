from __future__ import annotations

import json
import logging
import time
from copy import deepcopy
from pathlib import Path

import cv2
import numpy as np

from app_paths import app_dir, config_path
from logging_utils import configurar_logging
from video_stream import RTSPVideoStream


BASE_DIR = app_dir()
CONFIG_PATH = config_path()
WINDOW_NAME = "Calibrador - Contador de FluxoV2"

HANDLE_RADIUS = 12
LINE_HIT_RADIUS = 12


class Calibrador:
    def __init__(self, config: dict) -> None:
        self.config = config
        self._ensure_defaults()
        self.original_config = deepcopy(config)
        self.counting = self.config["counting"]
        self.crop_config = self.config.get("detection_roi_crop", {})
        self.drag_target: tuple[str, int | None] | None = None
        self.display_scale = 1.0
        self.last_mouse_pos = (0, 0)
        self.show_help = True

    def _ensure_defaults(self) -> None:
        counting = self.config["counting"]
        counting.setdefault("top_line", [[0, int(counting["top_zone_y"])], [1920, int(counting["top_zone_y"])]])
        counting.setdefault("entry_line", [[0, int(counting["entry_line_y"])], [1920, int(counting["entry_line_y"])]])

        crop_config = self.config.setdefault("detection_roi_crop", {"enabled": True, "margin": 100})
        crop_config.setdefault("mode", "manual")
        if "rect" not in crop_config:
            margin = int(crop_config.get("margin", 0))
            xs = [point[0] for point in counting["roi_polygon"]]
            ys = [point[1] for point in counting["roi_polygon"]]
            crop_config["rect"] = [min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin]

    def on_mouse(self, event, x, y, _flags, _param) -> None:
        original_x = int(x / self.display_scale)
        original_y = int(y / self.display_scale)
        self.last_mouse_pos = (original_x, original_y)

        if event == cv2.EVENT_LBUTTONDOWN:
            self.drag_target = self._pick_target(original_x, original_y)
        elif event == cv2.EVENT_MOUSEMOVE and self.drag_target:
            self._move_target(original_x, original_y)
        elif event == cv2.EVENT_LBUTTONUP:
            self.drag_target = None

    def draw(self, frame):
        overlay = frame.copy()
        roi = np.array(self.counting["roi_polygon"], dtype=np.int32)
        cv2.polylines(overlay, [roi], isClosed=True, color=(0, 180, 255), thickness=4)
        cv2.putText(
            overlay,
            "ROI validacao entrada",
            self._polygon_label_position(roi),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 180, 255),
            2,
        )

        for index, point in enumerate(self.counting["roi_polygon"]):
            x, y = point
            cv2.circle(overlay, (x, y), HANDLE_RADIUS, (0, 180, 255), -1)
            cv2.putText(overlay, str(index + 1), (x + 10, y - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)

        top_line = self.counting["top_line"]
        entry_line = self.counting["entry_line"]
        cv2.line(overlay, tuple(top_line[0]), tuple(top_line[1]), (255, 180, 0), 3)
        cv2.line(overlay, tuple(entry_line[0]), tuple(entry_line[1]), (0, 255, 0), 3)
        self._draw_line_handles(overlay, top_line, (255, 180, 0))
        self._draw_line_handles(overlay, entry_line, (0, 255, 0))
        cv2.putText(overlay, "Zona inicial", self._line_label_position(top_line), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 180, 0), 2)
        cv2.putText(overlay, "Linha de contagem", self._line_label_position(entry_line), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)

        crop_rect = self._crop_rect(frame.shape)
        if crop_rect:
            x1, y1, x2, y2 = crop_rect
            cv2.rectangle(overlay, (x1, y1), (x2, y2), (255, 0, 255), 2)
            for point in self._crop_corners():
                cv2.circle(overlay, tuple(point), HANDLE_RADIUS, (255, 0, 255), -1)
            cv2.putText(overlay, "Area IA YOLO", (x1 + 12, max(24, y1 - 10)), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 0, 255), 2)

        self._draw_panel(overlay)
        return self._resize_for_display(overlay)

    def save(self) -> None:
        with CONFIG_PATH.open("w", encoding="utf-8") as arquivo:
            json.dump(self.config, arquivo, indent=2)
            arquivo.write("\n")

    def reset(self) -> None:
        self.config.clear()
        self.config.update(deepcopy(self.original_config))
        self.counting = self.config["counting"]
        self.crop_config = self.config.get("detection_roi_crop", {})

    def _pick_target(self, x: int, y: int) -> tuple[str, int | None] | None:
        for index, point in enumerate(self.counting["roi_polygon"]):
            px, py = point
            if abs(px - x) <= HANDLE_RADIUS * 2 and abs(py - y) <= HANDLE_RADIUS * 2:
                return "roi", index

        for index, point in enumerate(self._crop_corners()):
            px, py = point
            if abs(px - x) <= HANDLE_RADIUS * 2 and abs(py - y) <= HANDLE_RADIUS * 2:
                return "crop", index

        for line_name in ("top_line", "entry_line"):
            for index, point in enumerate(self.counting[line_name]):
                px, py = point
                if abs(px - x) <= HANDLE_RADIUS * 2 and abs(py - y) <= HANDLE_RADIUS * 2:
                    return line_name, index

        return None

    def _move_target(self, x: int, y: int) -> None:
        target_type, index = self.drag_target
        if target_type == "roi" and index is not None:
            self.counting["roi_polygon"][index] = [x, y]
        elif target_type in ("top_line", "entry_line") and index is not None:
            self.counting[target_type][index] = [x, y]
            average_y = int((self.counting[target_type][0][1] + self.counting[target_type][1][1]) / 2)
            if target_type == "top_line":
                self.counting["top_zone_y"] = average_y
            else:
                self.counting["entry_line_y"] = average_y
        elif target_type == "crop" and index is not None:
            self._move_crop_corner(index, x, y)

    def _crop_rect(self, frame_shape) -> tuple[int, int, int, int] | None:
        if not self.crop_config.get("enabled", False):
            return None

        height, width = frame_shape[:2]
        if self.crop_config.get("mode") == "manual" and self.crop_config.get("rect"):
            x1, y1, x2, y2 = [int(value) for value in self.crop_config["rect"]]
            x1, x2 = sorted((max(0, x1), min(width, x2)))
            y1, y2 = sorted((max(0, y1), min(height, y2)))
            if x2 <= x1 or y2 <= y1:
                return None
            return x1, y1, x2, y2

        margin = int(self.crop_config.get("margin", 0))
        xs = [point[0] for point in self.counting["roi_polygon"]]
        ys = [point[1] for point in self.counting["roi_polygon"]]
        x1 = max(0, min(xs) - margin)
        y1 = max(0, min(ys) - margin)
        x2 = min(width, max(xs) + margin)
        y2 = min(height, max(ys) + margin)
        if x2 <= x1 or y2 <= y1:
            return None
        return x1, y1, x2, y2

    def _resize_for_display(self, frame):
        max_width = int(self.config.get("display_max_width", 1280) or 1280)
        max_height = int(self.config.get("display_max_height", 720) or 720)
        height, width = frame.shape[:2]
        self.display_scale = min(max_width / width, max_height / height, 1.0)
        if self.display_scale == 1.0:
            return frame
        return cv2.resize(frame, None, fx=self.display_scale, fy=self.display_scale, interpolation=cv2.INTER_AREA)

    def _draw_panel(self, frame) -> None:
        if not self.show_help:
            return

        panel_lines = [
            "Arraste: pontos laranja, cantos roxos, pontas da linha azul/verde",
            "S: salvar | R: restaurar | H: ajuda | Q: sair",
            "[: reduz margem YOLO auto | ]: aumenta margem YOLO auto",
            f"top_line={self.counting['top_line']} entry_line={self.counting['entry_line']}",
            f"crop_mode={self.crop_config.get('mode', 'auto')} crop_rect={self.crop_config.get('rect')} mouse={self.last_mouse_pos[0]},{self.last_mouse_pos[1]}",
        ]
        panel_width = 760
        panel_height = 32 + len(panel_lines) * 28
        cv2.rectangle(frame, (12, 12), (panel_width, panel_height), (0, 0, 0), -1)
        for index, text in enumerate(panel_lines):
            cv2.putText(frame, text, (24, 45 + index * 28), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)

    @staticmethod
    def _draw_line_handles(frame, line: list[list[int]], color: tuple[int, int, int]) -> None:
        for point in line:
            cv2.circle(frame, tuple(point), HANDLE_RADIUS, color, -1)

    @staticmethod
    def _line_label_position(line: list[list[int]]) -> tuple[int, int]:
        (x1, y1), (x2, y2) = line
        return min(x1, x2) + 24, max(24, min(y1, y2) - 10)

    @staticmethod
    def _polygon_label_position(polygon: np.ndarray) -> tuple[int, int]:
        x = int(np.min(polygon[:, 0])) + 12
        y = max(24, int(np.min(polygon[:, 1])) - 12)
        return x, y

    def _crop_corners(self) -> list[list[int]]:
        rect = self.crop_config.get("rect")
        if not rect:
            return []
        x1, y1, x2, y2 = [int(value) for value in rect]
        return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]

    def _move_crop_corner(self, index: int, x: int, y: int) -> None:
        x1, y1, x2, y2 = [int(value) for value in self.crop_config["rect"]]
        if index == 0:
            x1, y1 = x, y
        elif index == 1:
            x2, y1 = x, y
        elif index == 2:
            x2, y2 = x, y
        elif index == 3:
            x1, y2 = x, y
        self.crop_config["rect"] = [x1, y1, x2, y2]


def carregar_config() -> dict:
    with CONFIG_PATH.open("r", encoding="utf-8") as arquivo:
        return json.load(arquivo)


def configurar_logs() -> None:
    configurar_logging("calibrador", "calibrador.log")


def main() -> None:
    configurar_logs()
    logger = logging.getLogger("calibrador")
    config = carregar_config()
    calibrador = Calibrador(config)

    stream = RTSPVideoStream(
        rtsp_url=config["rtsp_url"],
        reconnect_delay_seconds=config["reconnect_delay_seconds"],
        buffer_size=config["capture_buffer_size"],
        frame_width=config.get("frame_width"),
        frame_height=config.get("frame_height"),
    ).start()

    cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW_NAME, int(config.get("display_max_width", 1280)), int(config.get("display_max_height", 720)))
    cv2.setMouseCallback(WINDOW_NAME, calibrador.on_mouse)
    logger.info("Calibrador iniciado. Pressione 's' para salvar ou 'q' para sair.")

    try:
        while True:
            frame, _frame_id = stream.read()
            if frame is None:
                time.sleep(0.05)
                continue

            cv2.imshow(WINDOW_NAME, calibrador.draw(frame))
            key = cv2.waitKey(20) & 0xFF
            if key == ord("q"):
                break
            if key == ord("s"):
                calibrador.save()
                logger.info("Configuracao salva em %s", CONFIG_PATH)
            elif key == ord("r"):
                calibrador.reset()
                logger.info("Configuracao restaurada para o estado inicial da sessao.")
            elif key == ord("h"):
                calibrador.show_help = not calibrador.show_help
            elif key == ord("["):
                calibrador.crop_config["margin"] = max(0, int(calibrador.crop_config.get("margin", 0)) - 10)
            elif key == ord("]"):
                calibrador.crop_config["margin"] = int(calibrador.crop_config.get("margin", 0)) + 10
    finally:
        logger.info("Encerrando calibrador...")
        stream.stop()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
