from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from envio_nuvem import EnvioNuvem, EventoEntrada
from persistencia import GravadorCSV
from tracker import Track


logger = logging.getLogger(__name__)


@dataclass
class TrackState:
    first_point: tuple[int, int]
    last_point: tuple[int, int]
    started_in_top_zone: bool
    was_above_line: bool
    blocked_by_internal_start: bool
    counted: bool = False
    history: list[tuple[int, int]] = field(default_factory=list)


class ContadorEntrada:
    def __init__(
        self,
        roi_polygon: list[list[int]],
        top_zone_y: int,
        entry_line_y: int,
        top_line: list[list[int]] | None,
        entry_line: list[list[int]] | None,
        min_downward_displacement: int,
        max_horizontal_ratio: float,
        internal_start_block_margin: int,
        gravador_csv: GravadorCSV,
        envio_nuvem: EnvioNuvem,
        salvar_imagens: bool = True,
        diretorio_imagens: str | Path = "capturas_entradas",
        salvar_frame_completo: bool = True,
        total_inicial: int = 0,
    ) -> None:
        self.roi_polygon = np.array(roi_polygon, dtype=np.int32)
        self.top_zone_y = top_zone_y
        self.entry_line_y = entry_line_y
        self.top_line = self._normalize_line(top_line, top_zone_y)
        self.entry_line = self._normalize_line(entry_line, entry_line_y)
        self.min_downward_displacement = min_downward_displacement
        self.max_horizontal_ratio = max_horizontal_ratio
        self.internal_start_block_margin = internal_start_block_margin
        self.gravador_csv = gravador_csv
        self.envio_nuvem = envio_nuvem
        self.salvar_imagens = salvar_imagens
        self.diretorio_imagens = Path(diretorio_imagens)
        self.salvar_frame_completo = salvar_frame_completo
        self.total_entradas = total_inicial
        self._states: dict[int, TrackState] = {}

    def update(self, tracks: list[Track], frame=None) -> list[EventoEntrada]:
        eventos: list[EventoEntrada] = []
        for track in tracks:
            cx, cy = track.centroid
            if not self._point_inside_roi((cx, cy)):
                continue

            state = self._states.get(track.track_id)
            if state is None:
                state = TrackState(
                    first_point=(cx, cy),
                    last_point=(cx, cy),
                    started_in_top_zone=self._is_above_or_on_line((cx, cy), self.top_line),
                    was_above_line=self._is_above_line((cx, cy), self.entry_line),
                    blocked_by_internal_start=self._is_internal_start((cx, cy)),
                    history=[(cx, cy)],
                )
                self._states[track.track_id] = state
                continue

            previous_point = state.last_point
            state.last_point = (cx, cy)
            state.history.append((cx, cy))
            state.history = state.history[-20:]
            if self._is_above_or_on_line((cx, cy), self.top_line):
                state.started_in_top_zone = True

            crossed_down = state.was_above_line and self._is_below_or_on_line((cx, cy), self.entry_line)
            if self._is_above_line((cx, cy), self.entry_line):
                state.was_above_line = True

            if state.counted or not crossed_down:
                continue

            if self._valid_downward_movement(state, previous_point, (cx, cy)):
                evento = self._registrar_evento(track.track_id)
                self._salvar_imagens_entrada(evento, track, frame)
                state.counted = True
                eventos.append(evento)

        return eventos

    def draw_overlay(self, frame, tracks: list[Track]) -> None:
        cv2.polylines(frame, [self.roi_polygon], isClosed=True, color=(0, 180, 255), thickness=4)
        cv2.putText(
            frame,
            "ROI validacao entrada",
            self._polygon_label_position(self.roi_polygon),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 180, 255),
            2,
        )
        cv2.line(frame, tuple(self.entry_line[0]), tuple(self.entry_line[1]), (0, 255, 0), 3)
        cv2.line(frame, tuple(self.top_line[0]), tuple(self.top_line[1]), (255, 180, 0), 3)
        cv2.putText(
            frame,
            "Linha de contagem",
            self._line_label_position(self.entry_line),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 255, 0),
            2,
        )
        cv2.putText(
            frame,
            "Zona inicial",
            self._line_label_position(self.top_line),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 180, 0),
            2,
        )

        for track in tracks:
            x1, y1, x2, y2 = [int(v) for v in track.bbox]
            cx, cy = track.centroid
            counted = self._states.get(track.track_id, TrackState((0, 0), (0, 0), False, False, False)).counted
            color = (0, 255, 0) if counted else (255, 255, 0)
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.circle(frame, (cx, cy), 4, color, -1)
            cv2.putText(frame, f"ID {track.track_id}", (x1, max(20, y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)

        cv2.rectangle(frame, (12, 12), (360, 72), (0, 0, 0), -1)
        cv2.putText(
            frame,
            f"Entradas: {self.total_entradas}",
            (24, 52),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.1,
            (0, 255, 0),
            2,
        )

    def _valid_downward_movement(
        self,
        state: TrackState,
        previous_point: tuple[int, int],
        current_point: tuple[int, int],
    ) -> bool:
        if state.blocked_by_internal_start or not state.started_in_top_zone:
            return False

        total_dx = abs(current_point[0] - state.first_point[0])
        total_dy = current_point[1] - state.first_point[1]
        step_dy = current_point[1] - previous_point[1]
        if total_dy < self.min_downward_displacement or step_dy <= 0:
            return False

        horizontal_ratio = total_dx / max(total_dy, 1)
        return horizontal_ratio <= self.max_horizontal_ratio

    def _registrar_evento(self, track_id: int) -> EventoEntrada:
        agora = datetime.now()
        evento = EventoEntrada(data=agora.strftime("%Y-%m-%d"), horario=agora.strftime("%H:%M:%S"), id_cliente=track_id)
        self.gravador_csv.registrar_entrada(evento)
        self.envio_nuvem.enviar_evento(evento)
        self.total_entradas += 1
        logger.info("Entrada confirmada: id=%s total=%s", track_id, self.total_entradas)
        return evento

    def _salvar_imagens_entrada(self, evento: EventoEntrada, track: Track, frame) -> None:
        if not self.salvar_imagens or frame is None:
            return

        ano, mes, dia = evento.data.split("-")
        diretorio_evento = self.diretorio_imagens / ano / mes / dia
        diretorio_evento.mkdir(parents=True, exist_ok=True)
        timestamp = f"{evento.data}_{evento.horario.replace(':', '-')}_id-{evento.id_cliente}"
        x1, y1, x2, y2 = self._clip_bbox(track.bbox, frame.shape[1], frame.shape[0])
        if x2 <= x1 or y2 <= y1:
            logger.warning("Nao foi possivel salvar crop da entrada id=%s: bbox invalido", evento.id_cliente)
            return

        crop = frame[y1:y2, x1:x2]
        crop_path = diretorio_evento / f"{timestamp}_crop.jpg"
        cv2.imwrite(str(crop_path), crop)

        if self.salvar_frame_completo:
            frame_path = diretorio_evento / f"{timestamp}_frame.jpg"
            cv2.imwrite(str(frame_path), frame)

        logger.info("Imagem da entrada salva: %s", crop_path)

    def _point_inside_roi(self, point: tuple[int, int]) -> bool:
        return cv2.pointPolygonTest(self.roi_polygon, point, False) >= 0

    def _is_internal_start(self, point: tuple[int, int]) -> bool:
        return self._signed_distance_to_line(point, self.entry_line) >= -self.internal_start_block_margin

    @staticmethod
    def _normalize_line(line: list[list[int]] | None, fallback_y: int) -> list[list[int]]:
        if line and len(line) == 2:
            return [[int(line[0][0]), int(line[0][1])], [int(line[1][0]), int(line[1][1])]]
        return [[0, int(fallback_y)], [10000, int(fallback_y)]]

    @staticmethod
    def _signed_distance_to_line(point: tuple[int, int], line: list[list[int]]) -> float:
        (x1, y1), (x2, y2) = line
        px, py = point
        dx = x2 - x1
        dy = y2 - y1
        length = max((dx * dx + dy * dy) ** 0.5, 1.0)
        return (dx * (py - y1) - dy * (px - x1)) / length

    def _is_above_line(self, point: tuple[int, int], line: list[list[int]]) -> bool:
        return self._signed_distance_to_line(point, line) < 0

    def _is_above_or_on_line(self, point: tuple[int, int], line: list[list[int]]) -> bool:
        return self._signed_distance_to_line(point, line) <= 0

    def _is_below_or_on_line(self, point: tuple[int, int], line: list[list[int]]) -> bool:
        return self._signed_distance_to_line(point, line) >= 0

    @staticmethod
    def _line_label_position(line: list[list[int]]) -> tuple[int, int]:
        (x1, y1), (x2, y2) = line
        return min(x1, x2) + 24, max(24, min(y1, y2) - 10)

    @staticmethod
    def _polygon_label_position(polygon: np.ndarray) -> tuple[int, int]:
        x = int(np.min(polygon[:, 0])) + 12
        y = max(24, int(np.min(polygon[:, 1])) - 12)
        return x, y

    @staticmethod
    def _clip_bbox(bbox: tuple[float, float, float, float], width: int, height: int) -> tuple[int, int, int, int]:
        x1, y1, x2, y2 = [int(round(value)) for value in bbox]
        return max(0, x1), max(0, y1), min(width, x2), min(height, y2)
