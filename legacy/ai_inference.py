"""
AI Gateway — Inference Engine
ONNX Runtime + lightweight NumPy-only tracking.
Optimized for RPi4 ARM64 — no PyTorch dependency.
"""
import cv2
import numpy as np
import onnxruntime as ort
from pathlib import Path
from typing import List, Tuple, Optional, Dict
from dataclasses import dataclass
import time
import logging

logger = logging.getLogger(__name__)

@dataclass
class Detection:
    bbox: np.ndarray          # [x1, y1, x2, y2]
    conf: float
    cls_id: int
    cls_name: str = "person"

@dataclass
class Track:
    track_id: int
    bbox: np.ndarray          # [x1, y1, x2, y2]
    conf: float
    cls_id: int
    age: int = 0              # frames since last detection
    hits: int = 0             # total matched frames
    center: np.ndarray = None

class YOLOONNX:
    """
    ONNX Runtime inference for YOLO models.
    Expects: NCHW input, outputs [num_detections, 6] for YOLO11/8.
    """

    def __init__(self, model_path: str, input_size: int = 640, conf_thresh: float = 0.25,
                 iou_thresh: float = 0.45, num_threads: int = 4):
        self.model_path = Path(model_path)
        self.input_size = input_size
        self.conf_thresh = conf_thresh
        self.iou_thresh = iou_thresh

        if not self.model_path.exists():
            raise FileNotFoundError(f"Model not found: {model_path}")

        opts = ort.SessionOptions()
        opts.inter_op_num_threads = num_threads
        opts.intra_op_num_threads = num_threads
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ALL

        self.session = ort.InferenceSession(
            str(self.model_path),
            sess_options=opts,
            providers=["CPUExecutionProvider"]
        )

        self.input_name = self.session.get_inputs()[0].name
        self.input_shape = self.session.get_inputs()[0].shape  # [batch, ch, H, W]
        self.output_names = [o.name for o in self.session.get_outputs()]

        self._warmup()
        logger.info(f"Loaded ONNX model: {model_path} | Input: {self.input_shape}")

    def _warmup(self, n: int = 3):
        dummy = np.zeros((1, 3, self.input_size, self.input_size), dtype=np.float32)
        for _ in range(n):
            self.session.run(self.output_names, {self.input_name: dummy})

    @staticmethod
    def letterbox(img: np.ndarray, new_shape: int = 640, color: Tuple[int, int, int] = (114, 114, 114)):
        """Resize with aspect-ratio preserved (letterbox)."""
        shape = img.shape[:2]  # [H, W]
        if isinstance(new_shape, int):
            new_shape = (new_shape, new_shape)

        # Scale ratio
        r = min(new_shape[0] / shape[0], new_shape[1] / shape[1])
        new_unpad = (int(round(shape[1] * r)), int(round(shape[0] * r)))

        dw, dh = new_shape[1] - new_unpad[0], new_shape[0] - new_unpad[1]
        dw, dh = dw / 2, dh / 2

        if shape[::-1] != new_unpad:
            img = cv2.resize(img, new_unpad, interpolation=cv2.INTER_LINEAR)

        top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
        left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
        img = cv2.copyMakeBorder(img, top, bottom, left, right, cv2.BORDER_CONSTANT, value=color)
        return img, r, (dw, dh)

    def preprocess(self, img: np.ndarray) -> Tuple[np.ndarray, float, Tuple[float, float]]:
        """Convert BGR image to NCHW normalized float tensor."""
        img_letter, ratio, dwdh = self.letterbox(img, self.input_size)
        img_rgb = cv2.cvtColor(img_letter, cv2.COLOR_BGR2RGB)
        img_t = img_rgb.transpose(2, 0, 1)  # HWC → CHW
        img_t = np.ascontiguousarray(img_t, dtype=np.float32) / 255.0
        img_t = img_t[None, ...]  # Add batch dim
        return img_t, ratio, dwdh

    def postprocess(self, outputs, ratio: float, dwdh: Tuple[float, float],
                    orig_h: int, orig_w: int) -> List[Detection]:
        """
        Parse ONNX outputs and convert to detections.
        YOLO11/8 ONNX exports: [batch, num_dets, 6] where 6 = [x, y, w, h, conf, cls]
        """
        predictions = np.squeeze(outputs[0])  # [num_dets, 6]

        # Filter by confidence
        mask = predictions[:, 4] > self.conf_thresh
        predictions = predictions[mask]

        if len(predictions) == 0:
            return []

        # Convert cxcywh → xyxy
        boxes = predictions[:, :4].copy()
        boxes[:, 0] = boxes[:, 0] - boxes[:, 2] / 2  # x1
        boxes[:, 1] = boxes[:, 1] - boxes[:, 3] / 2  # y1
        boxes[:, 2] = boxes[:, 0] + boxes[:, 2]     # x2
        boxes[:, 3] = boxes[:, 1] + boxes[:, 3]     # y2

        scores = predictions[:, 4]
        classes = predictions[:, 5].astype(int)

        # Scale back to original image
        boxes -= np.array([dwdh[0], dwdh[1], dwdh[0], dwdh[1]])
        boxes /= ratio
        np.clip(boxes, 0, [orig_w, orig_h, orig_w, orig_h], out=boxes)

        # NMS
        indices = cv2.dnn.NMSBoxes(
            boxes.tolist(), scores.tolist(),
            self.conf_thresh, self.iou_thresh
        )

        detections = []
        if len(indices) > 0:
            for i in indices.flatten():
                detections.append(Detection(
                    bbox=boxes[i],
                    conf=float(scores[i]),
                    cls_id=int(classes[i])
                ))
        return detections

    def predict(self, img: np.ndarray) -> Tuple[List[Detection], float]:
        """Run inference on a BGR image. Returns (detections, latency_ms)."""
        t0 = time.perf_counter()

        tensor, ratio, dwdh = self.preprocess(img)
        outputs = self.session.run(self.output_names, {self.input_name: tensor})
        detections = self.postprocess(outputs, ratio, dwdh, img.shape[0], img.shape[1])

        latency = (time.perf_counter() - t0) * 1000
        return detections, latency


class SORTTracker:
    """
    Lightweight SORT tracker — pure NumPy, no PyTorch.
    Simplified for RPi4: no deep ReID, only IoU-based matching.
    """

    def __init__(self, max_age: int = 30, min_hits: int = 3, iou_threshold: float = 0.3):
        self.max_age = max_age
        self.min_hits = min_hits
        self.iou_threshold = iou_threshold
        self.tracks: List[Track] = []
        self._next_id = 1

    @staticmethod
    def _iou(box1: np.ndarray, box2: np.ndarray) -> float:
        """Compute IoU between two xyxy boxes."""
        x1 = max(box1[0], box2[0])
        y1 = max(box1[1], box2[1])
        x2 = min(box1[2], box2[2])
        y2 = min(box1[3], box2[3])
        inter = max(0, x2 - x1) * max(0, y2 - y1)
        area1 = (box1[2] - box1[0]) * (box1[3] - box1[1])
        area2 = (box2[2] - box2[0]) * (box2[3] - box2[1])
        union = area1 + area2 - inter
        return inter / union if union > 0 else 0.0

    def _match(self, detections: List[Detection]) -> Tuple[List[Tuple[int, int]], List[int], List[int]]:
        """
        Hungarian-style greedy matching via IoU.
        Returns: (matched_pairs, unmatched_track_indices, unmatched_det_indices)
        """
        if len(self.tracks) == 0 or len(detections) == 0:
            return [], list(range(len(self.tracks))), list(range(len(detections)))

        cost_matrix = np.zeros((len(self.tracks), len(detections)))
        for i, trk in enumerate(self.tracks):
            for j, det in enumerate(detections):
                cost_matrix[i, j] = 1.0 - self._iou(trk.bbox, det.bbox)

        # Greedy: for each track, find best detection
        matched = []
        unmatched_tracks = set(range(len(self.tracks)))
        unmatched_dets = set(range(len(detections)))

        # Sort tracks by age (youngest first — prioritize updating recent tracks)
        track_order = sorted(range(len(self.tracks)), key=lambda i: self.tracks[i].age)

        for ti in track_order:
            if len(unmatched_dets) == 0:
                break
            best_iou = self.iou_threshold
            best_di = -1
            for di in unmatched_dets:
                iou = 1.0 - cost_matrix[ti, di]
                if iou > best_iou:
                    best_iou = iou
                    best_di = di
            if best_di >= 0:
                matched.append((ti, best_di))
                unmatched_tracks.discard(ti)
                unmatched_dets.discard(best_di)

        return matched, list(unmatched_tracks), list(unmatched_dets)

    def update(self, detections: List[Detection]) -> List[Track]:
        """Update tracks with new detections. Return confirmed tracks."""
        # Increment age for all tracks
        for t in self.tracks:
            t.age += 1

        matched, unmatched_tracks, unmatched_dets = self._match(detections)

        # Update matched tracks
        for ti, di in matched:
            det = detections[di]
            self.tracks[ti].bbox = det.bbox
            self.tracks[ti].conf = det.conf
            self.tracks[ti].cls_id = det.cls_id
            self.tracks[ti].age = 0
            self.tracks[ti].hits += 1
            cx = (det.bbox[0] + det.bbox[2]) / 2
            cy = (det.bbox[1] + det.bbox[3]) / 2
            self.tracks[ti].center = np.array([cx, cy])

        # Create new tracks for unmatched detections
        for di in unmatched_dets:
            det = detections[di]
            cx = (det.bbox[0] + det.bbox[2]) / 2
            cy = (det.bbox[1] + det.bbox[3]) / 2
            self.tracks.append(Track(
                track_id=self._next_id,
                bbox=det.bbox,
                conf=det.conf,
                cls_id=det.cls_id,
                age=0,
                hits=1,
                center=np.array([cx, cy])
            ))
            self._next_id += 1

        # Remove dead tracks
        self.tracks = [t for t in self.tracks if t.age <= self.max_age]

        # Return confirmed tracks (have enough hits)
        confirmed = [t for t in self.tracks if t.hits >= self.min_hits or t.age == 0]
        return confirmed

    def reset(self):
        self.tracks.clear()
        self._next_id = 1


class Pipeline:
    """
    Inference + tracking pipeline for a single camera.
    Handles detection → tracking → metadata generation.
    """

    def __init__(self, detector: YOLOONNX, tracker: SORTTracker,
                 frame_skip: int = 2, class_filter: Optional[List[int]] = None):
        self.detector = detector
        self.tracker = tracker
        self.frame_skip = frame_skip
        self.class_filter = class_filter or [0]  # default: person class
        self._frame_counter = 0
        self._last_tracks: List[Track] = []
        self._last_latency = 0.0

    def process(self, frame: np.ndarray) -> Tuple[List[Track], float, float]:
        """
        Process a single frame.
        Returns: (tracks, inference_latency_ms, effective_fps_estimate)
        """
        self._frame_counter += 1

        # Only run inference every N frames
        if self._frame_counter % self.frame_skip == 0:
            t0 = time.perf_counter()
            detections, latency = self.detector.predict(frame)
            self._last_latency = latency

            # Filter by class
            if self.class_filter:
                detections = [d for d in detections if d.cls_id in self.class_filter]

            tracks = self.tracker.update(detections)
            self._last_tracks = tracks
        else:
            tracks = self._last_tracks
            latency = 0.0

        effective_fps = 1000.0 / max(self._last_latency * self.frame_skip, 1.0)
        return tracks, latency, effective_fps

    def get_metadata(self, tracks: List[Track], camera_code: str) -> List[Dict]:
        """Generate Redis-compatible metadata per track."""
        now = time.time()
        return [
            {
                "camera_code": camera_code,
                "track_id": int(t.track_id),
                "bbox": [float(x) for x in t.bbox],
                "confidence": float(t.conf),
                "class_id": int(t.cls_id),
                "timestamp": now,
                "center": [float(t.center[0]), float(t.center[1])] if t.center is not None else None,
            }
            for t in tracks
        ]
