from __future__ import annotations

from ultralytics import YOLO

from tracker import Detection


class PersonDetector:
    def __init__(
        self,
        model_path: str,
        confidence_threshold: float,
        person_class_id: int = 0,
        detection_filter: dict | None = None,
        crop_polygon: list[list[int]] | None = None,
        crop_rect: list[int] | None = None,
        crop_margin: int = 0,
        model_imgsz: int = 416,
        torch_threads: int = 0,
        torch_interop_threads: int = 0,
    ) -> None:
        self._configure_torch_threads(torch_threads, torch_interop_threads)
        self.model = YOLO(model_path)
        self.confidence_threshold = confidence_threshold
        self.person_class_id = person_class_id
        self.detection_filter = detection_filter or {}
        self.crop_polygon = crop_polygon or []
        self.crop_rect = crop_rect
        self.crop_margin = crop_margin
        self.model_imgsz = model_imgsz

    def detect(self, frame) -> list[Detection]:
        inference_frame, offset_x, offset_y = self._crop_frame(frame)
        results = self.model.predict(
            inference_frame,
            conf=self.confidence_threshold,
            classes=[self.person_class_id],
            imgsz=self.model_imgsz,
            verbose=False,
        )
        detections: list[Detection] = []
        for result in results:
            if result.boxes is None:
                continue
            for box in result.boxes:
                confidence = float(box.conf[0])
                x1, y1, x2, y2 = [float(value) for value in box.xyxy[0]]
                x1, y1, x2, y2 = x1 + offset_x, y1 + offset_y, x2 + offset_x, y2 + offset_y
                if not self._is_valid_bbox(x1, y1, x2, y2):
                    continue
                detections.append(Detection(bbox=(x1, y1, x2, y2), confidence=confidence))
        return detections

    def get_crop_rect(self, frame_shape) -> tuple[int, int, int, int] | None:
        if self.crop_rect:
            height, width = frame_shape[:2]
            x1, y1, x2, y2 = [int(value) for value in self.crop_rect]
            x1, x2 = sorted((max(0, x1), min(width, x2)))
            y1, y2 = sorted((max(0, y1), min(height, y2)))
            if x2 <= x1 or y2 <= y1:
                return None
            return x1, y1, x2, y2

        if not self.crop_polygon:
            return None

        height, width = frame_shape[:2]
        xs = [point[0] for point in self.crop_polygon]
        ys = [point[1] for point in self.crop_polygon]
        x1 = max(0, min(xs) - self.crop_margin)
        y1 = max(0, min(ys) - self.crop_margin)
        x2 = min(width, max(xs) + self.crop_margin)
        y2 = min(height, max(ys) + self.crop_margin)
        if x2 <= x1 or y2 <= y1:
            return None
        return x1, y1, x2, y2

    def _crop_frame(self, frame):
        crop_rect = self.get_crop_rect(frame.shape)
        if crop_rect is None:
            return frame, 0, 0

        x1, y1, x2, y2 = crop_rect
        return frame[y1:y2, x1:x2], x1, y1

    def _is_valid_bbox(self, x1: float, y1: float, x2: float, y2: float) -> bool:
        width = x2 - x1
        height = y2 - y1
        if width <= 0 or height <= 0:
            return False

        area = width * height
        aspect_ratio = width / height
        return (
            width >= float(self.detection_filter.get("min_width", 0))
            and height >= float(self.detection_filter.get("min_height", 0))
            and area >= float(self.detection_filter.get("min_area", 0))
            and aspect_ratio >= float(self.detection_filter.get("min_aspect_ratio", 0))
            and aspect_ratio <= float(self.detection_filter.get("max_aspect_ratio", 999))
        )

    @staticmethod
    def _configure_torch_threads(torch_threads: int, torch_interop_threads: int) -> None:
        try:
            import torch

            if torch_threads > 0:
                torch.set_num_threads(torch_threads)
            if torch_interop_threads > 0:
                torch.set_num_interop_threads(torch_interop_threads)
        except (ImportError, RuntimeError):
            return
