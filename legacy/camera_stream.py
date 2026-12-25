"""
AI Gateway — Camera Stream Module
RTSP capture, frame buffer, MJPEG streaming for RPi4.
Supports OpenCV backends: GStreamer (HW accel) → FFMPEG fallback.
"""
import cv2
import numpy as np
import threading
import time
import asyncio
from collections import deque
from typing import Optional, Dict
from dataclasses import dataclass, field
import logging

logger = logging.getLogger(__name__)

@dataclass
class StreamConfig:
    rtsp_url: str
    camera_code: str
    target_fps: float = 15.0
    buffer_size: int = 3          # frames in ring buffer
    frame_skip: int = 1           # inference runs every N frames
    use_gstreamer: bool = True    # try GStreamer pipeline first
    resolution: tuple = (640, 360)  # output resolution


class CameraStream:
    """Per-camera threaded capture with frame buffer."""

    def __init__(self, cfg: StreamConfig):
        self.cfg = cfg
        self._cap: Optional[cv2.VideoCapture] = None
        self._latest_frame: Optional[np.ndarray] = None
        self._buffer: deque = deque(maxlen=cfg.buffer_size)
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._frame_count = 0
        self._last_frame_time = 0.0
        self._fps = 0.0
        self._connected = False
        self._error_msg = ""

    @property
    def latest_frame(self) -> Optional[np.ndarray]:
        with self._lock:
            return self._latest_frame.copy() if self._latest_frame is not None else None

    @property
    def is_connected(self) -> bool:
        return self._connected and self._running

    @property
    def fps(self) -> float:
        return self._fps

    @property
    def error_msg(self) -> str:
        return self._error_msg

    def _build_gstreamer_pipeline(self) -> str:
        """GStreamer pipeline for RPi4 hardware decoding."""
        # Try v4l2h264dec (RPi4 hardware), fallback to avdec_h264
        return (
            f"rtspsrc location={self.cfg.rtsp_url} latency=0 buffer-mode=auto ! "
            "rtph264depay ! h264parse ! "
            "v4l2h264dec ! "  # HW decode on RPi4
            "videoconvert ! videoscale ! "
            f"video/x-raw, width={self.cfg.resolution[0]}, height={self.cfg.resolution[1]} ! "
            "appsink drop=true max-buffers=1"
        )

    def _connect(self) -> bool:
        """Attempt to connect to camera."""
        self._error_msg = ""
        backends = []

        if self.cfg.use_gstreamer and cv2.getBuildInformation().find("GStreamer:") != -1:
            backends.append((cv2.CAP_GSTREAMER, self._build_gstreamer_pipeline()))

        # Always try direct FFMPEG as fallback
        backends.append((cv2.CAP_FFMPEG, self.cfg.rtsp_url))

        for backend, source in backends:
            self._cap = cv2.VideoCapture(source, backend)
            if self._cap.isOpened():
                self._connected = True
                logger.info(f"[{self.cfg.camera_code}] Connected via {backend}")
                # Warm up — grab a few frames
                for _ in range(3):
                    self._cap.read()
                return True

        self._cap = None
        self._connected = False
        self._error_msg = f"Failed to connect to {self.cfg.rtsp_url}"
        logger.error(self._error_msg)
        return False

    def start(self) -> bool:
        if self._running:
            return True
        if not self._connect():
            return False
        self._running = True
        self._thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)
        if self._cap:
            self._cap.release()
            self._cap = None
        self._connected = False

    def _capture_loop(self):
        """Background thread: grab frames continuously."""
        while self._running:
            if self._cap is None or not self._cap.isOpened():
                logger.warning(f"[{self.cfg.camera_code}] Lost connection, reconnecting...")
                time.sleep(2.0)
                self._connect()
                continue

            ret, frame = self._cap.read()
            if not ret:
                logger.warning(f"[{self.cfg.camera_code}] Frame read failed")
                time.sleep(0.1)
                continue

            now = time.time()
            # FPS calculation
            if self._last_frame_time > 0:
                self._fps = 0.9 * self._fps + 0.1 * (1.0 / max(now - self._last_frame_time, 0.001))
            self._last_frame_time = now
            self._frame_count += 1

            # Resize to target resolution
            if frame.shape[1] != self.cfg.resolution[0] or frame.shape[0] != self.cfg.resolution[1]:
                frame = cv2.resize(frame, self.cfg.resolution)

            with self._lock:
                self._latest_frame = frame
                self._buffer.append(frame)

    def get_jpeg(self, quality: int = 85) -> Optional[bytes]:
        """Get latest frame as JPEG bytes for MJPEG streaming."""
        frame = self.latest_frame
        if frame is None:
            return None
        ret, buf = cv2.imencode('.jpg', frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        return buf.tobytes() if ret else None

    def get_snapshot(self, quality: int = 95) -> Optional[bytes]:
        """Get frozen snapshot as JPEG (high quality for config)."""
        return self.get_jpeg(quality)


class StreamManager:
    """Manages multiple camera streams concurrently."""

    def __init__(self):
        self._streams: Dict[str, CameraStream] = {}
        self._lock = threading.Lock()

    def add_camera(self, camera_code: str, rtsp_url: str, **kwargs) -> CameraStream:
        with self._lock:
            if camera_code in self._streams:
                return self._streams[camera_code]
            cfg = StreamConfig(rtsp_url=rtsp_url, camera_code=camera_code, **kwargs)
            stream = CameraStream(cfg)
            stream.start()
            self._streams[camera_code] = stream
            return stream

    def remove_camera(self, camera_code: str):
        with self._lock:
            if camera_code in self._streams:
                self._streams[camera_code].stop()
                del self._streams[camera_code]

    def get_stream(self, camera_code: str) -> Optional[CameraStream]:
        with self._lock:
            return self._streams.get(camera_code)

    def all_streams(self) -> Dict[str, CameraStream]:
        with self._lock:
            return dict(self._streams)

    def stop_all(self):
        with self._lock:
            for stream in self._streams.values():
                stream.stop()
            self._streams.clear()
