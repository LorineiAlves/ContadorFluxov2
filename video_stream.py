from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

import cv2


logger = logging.getLogger(__name__)


@dataclass
class StreamStatus:
    connected: bool = False
    last_error: str | None = None
    reconnects: int = 0
    last_frame_at: float = 0.0


class RTSPVideoStream:
    def __init__(
        self,
        rtsp_url: str,
        reconnect_delay_seconds: float = 3.0,
        buffer_size: int = 1,
        frame_width: int | None = None,
        frame_height: int | None = None,
    ) -> None:
        self.rtsp_url = rtsp_url
        self.reconnect_delay_seconds = reconnect_delay_seconds
        self.buffer_size = buffer_size
        self.frame_width = frame_width
        self.frame_height = frame_height
        self.status = StreamStatus()
        self._capture: cv2.VideoCapture | None = None
        self._frame = None
        self._frame_id = 0
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> "RTSPVideoStream":
        self._thread = threading.Thread(target=self._reader_loop, name="rtsp-reader", daemon=True)
        self._thread.start()
        return self

    def read(self):
        with self._lock:
            if self._frame is None:
                return None, self._frame_id
            return self._frame.copy(), self._frame_id

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)
        self._release_capture()

    def _open_capture(self) -> bool:
        self._release_capture()
        logger.info("Conectando ao RTSP...")
        capture = cv2.VideoCapture(self.rtsp_url, cv2.CAP_FFMPEG)
        capture.set(cv2.CAP_PROP_BUFFERSIZE, self.buffer_size)

        if self.frame_width:
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, self.frame_width)
        if self.frame_height:
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self.frame_height)

        if not capture.isOpened():
            self.status.connected = False
            self.status.last_error = "Nao foi possivel abrir o stream RTSP"
            logger.warning("%s. Nova tentativa em %.1fs", self.status.last_error, self.reconnect_delay_seconds)
            return False

        self._capture = capture
        self.status.connected = True
        self.status.last_error = None
        logger.info("RTSP conectado com sucesso.")
        return True

    def _reader_loop(self) -> None:
        while not self._stop_event.is_set():
            if self._capture is None or not self.status.connected:
                self.status.reconnects += 1
                if not self._open_capture():
                    time.sleep(self.reconnect_delay_seconds)
                    continue

            ok, frame = self._capture.read()
            if not ok or frame is None:
                self.status.connected = False
                self.status.last_error = "Falha ao ler frame"
                logger.warning("Falha ao ler frame. Tentando reconectar...")
                time.sleep(self.reconnect_delay_seconds)
                continue

            with self._lock:
                self._frame = frame
                self._frame_id += 1
                self.status.last_frame_at = time.monotonic()

    def _release_capture(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None
