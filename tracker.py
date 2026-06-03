from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class Detection:
    bbox: tuple[float, float, float, float]
    confidence: float


@dataclass(frozen=True)
class Track:
    track_id: int
    bbox: tuple[float, float, float, float]
    confidence: float

    @property
    def centroid(self) -> tuple[int, int]:
        x1, y1, x2, y2 = self.bbox
        return int((x1 + x2) / 2), int((y1 + y2) / 2)


class CentroidKalmanTracker:
    """SORT-like tracker simples com Kalman e associacao por IoU."""

    def __init__(
        self,
        max_lost_frames: int = 30,
        iou_threshold: float = 0.3,
        min_hits: int = 2,
        start_id: int = 0,
    ) -> None:
        self.max_lost_frames = max_lost_frames
        self.iou_threshold = iou_threshold
        self.min_hits = min_hits
        self._next_id = max(0, start_id)
        self._tracks: dict[int, dict] = {}

    @property
    def next_id(self) -> int:
        return self._next_id

    def update(self, detections: list[Detection]) -> list[Track]:
        for state in self._tracks.values():
            prediction = state["kalman"].predict()
            cx, cy = float(prediction[0]), float(prediction[1])
            w, h = state["size"]
            state["bbox"] = self._bbox_from_center(cx, cy, w, h)
            state["lost"] += 1

        matches, unmatched_tracks, unmatched_detections = self._associate(detections)

        for track_id, det_index in matches:
            detection = detections[det_index]
            self._update_track(track_id, detection)

        for det_index in unmatched_detections:
            self._create_track(detections[det_index])

        for track_id in list(unmatched_tracks):
            if self._tracks[track_id]["lost"] > self.max_lost_frames:
                del self._tracks[track_id]

        active: list[Track] = []
        for track_id, state in self._tracks.items():
            if state["hits"] >= self.min_hits and state["lost"] <= self.max_lost_frames:
                active.append(Track(track_id=track_id, bbox=state["bbox"], confidence=state["confidence"]))
        return active

    def _create_track(self, detection: Detection) -> None:
        x1, y1, x2, y2 = detection.bbox
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        kalman = cv2.KalmanFilter(4, 2)
        kalman.transitionMatrix = np.array(
            [[1, 0, 1, 0], [0, 1, 0, 1], [0, 0, 1, 0], [0, 0, 0, 1]], dtype=np.float32
        )
        kalman.measurementMatrix = np.array([[1, 0, 0, 0], [0, 1, 0, 0]], dtype=np.float32)
        kalman.processNoiseCov = np.eye(4, dtype=np.float32) * 0.03
        kalman.measurementNoiseCov = np.eye(2, dtype=np.float32) * 0.5
        kalman.errorCovPost = np.eye(4, dtype=np.float32)
        kalman.statePost = np.array([[cx], [cy], [0], [0]], dtype=np.float32)

        self._tracks[self._next_id] = {
            "kalman": kalman,
            "bbox": detection.bbox,
            "size": (x2 - x1, y2 - y1),
            "confidence": detection.confidence,
            "hits": 1,
            "lost": 0,
        }
        self._next_id += 1

    def _update_track(self, track_id: int, detection: Detection) -> None:
        x1, y1, x2, y2 = detection.bbox
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        state = self._tracks[track_id]
        state["kalman"].correct(np.array([[cx], [cy]], dtype=np.float32))
        state["bbox"] = detection.bbox
        state["size"] = (x2 - x1, y2 - y1)
        state["confidence"] = detection.confidence
        state["hits"] += 1
        state["lost"] = 0

    def _associate(self, detections: list[Detection]) -> tuple[list[tuple[int, int]], set[int], set[int]]:
        track_ids = list(self._tracks.keys())
        unmatched_tracks = set(track_ids)
        unmatched_detections = set(range(len(detections)))
        if not track_ids or not detections:
            return [], unmatched_tracks, unmatched_detections

        pairs: list[tuple[float, int, int]] = []
        for track_id in track_ids:
            for det_index, detection in enumerate(detections):
                score = self._iou(self._tracks[track_id]["bbox"], detection.bbox)
                if score >= self.iou_threshold:
                    pairs.append((score, track_id, det_index))

        matches: list[tuple[int, int]] = []
        for _, track_id, det_index in sorted(pairs, reverse=True):
            if track_id not in unmatched_tracks or det_index not in unmatched_detections:
                continue
            matches.append((track_id, det_index))
            unmatched_tracks.remove(track_id)
            unmatched_detections.remove(det_index)

        return matches, unmatched_tracks, unmatched_detections

    @staticmethod
    def _bbox_from_center(cx: float, cy: float, w: float, h: float) -> tuple[float, float, float, float]:
        return cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2

    @staticmethod
    def _iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
        ax1, ay1, ax2, ay2 = a
        bx1, by1, bx2, by2 = b
        inter_x1, inter_y1 = max(ax1, bx1), max(ay1, by1)
        inter_x2, inter_y2 = min(ax2, bx2), min(ay2, by2)
        inter_w, inter_h = max(0.0, inter_x2 - inter_x1), max(0.0, inter_y2 - inter_y1)
        intersection = inter_w * inter_h
        area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
        area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
        union = area_a + area_b - intersection
        return intersection / union if union > 0 else 0.0
