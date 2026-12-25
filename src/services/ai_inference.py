import os
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional, Sequence, Tuple


COCO_CLASS_NAMES = [
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear",
    "hair drier", "toothbrush",
]


@dataclass(frozen=True)
class Detection:
    class_id: int
    class_name: str
    confidence: float
    bbox: List[float]


class AIInferenceService:
    """Lazy ONNX Runtime wrapper for local YOLO-style object detection models."""

    def __init__(
        self,
        model_path: Optional[str] = None,
        confidence_threshold: Optional[float] = None,
        iou_threshold: Optional[float] = None,
    ):
        self.model_path = self._resolve_model_path(model_path)
        self.confidence_threshold = confidence_threshold or float(os.getenv("AI_CONFIDENCE_THRESHOLD", "0.25"))
        self.iou_threshold = iou_threshold or float(os.getenv("AI_IOU_THRESHOLD", "0.45"))
        self._session = None
        self._input_name = ""
        self._output_names: List[str] = []
        self._input_size = int(os.getenv("AI_MODEL_INPUT_SIZE", "0")) or None
        self._lock = Lock()

    @staticmethod
    def _resolve_model_path(model_path: Optional[str]) -> Path:
        configured_path = model_path or os.getenv("AI_MODEL_PATH")
        if configured_path:
            path = Path(configured_path)
            if not path.is_absolute():
                path = Path.cwd() / path
            return path

        models_dir = Path(os.getenv("MODELS_DIR", "models"))
        if not models_dir.is_absolute():
            models_dir = Path.cwd() / models_dir

        models = sorted(models_dir.glob("*.onnx"))
        if not models:
            raise FileNotFoundError(f"No .onnx model found in {models_dir}")
        return models[0]

    def status(self) -> Dict[str, Any]:
        return {
            "model_path": str(self.model_path),
            "model_exists": self.model_path.exists(),
            "loaded": self._session is not None,
            "input_size": self._input_size,
            "confidence_threshold": self.confidence_threshold,
            "iou_threshold": self.iou_threshold,
        }

    def load(self) -> None:
        if self._session is not None:
            return

        with self._lock:
            if self._session is not None:
                return
            if not self.model_path.exists():
                raise FileNotFoundError(f"Model not found: {self.model_path}")

            try:
                import onnxruntime as ort
            except ImportError as exc:
                raise RuntimeError("onnxruntime is required. Install dependencies with: pip install -r requirements.txt") from exc

            options = ort.SessionOptions()
            options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            options.intra_op_num_threads = int(os.getenv("AI_INTRA_OP_THREADS", "2"))
            options.inter_op_num_threads = int(os.getenv("AI_INTER_OP_THREADS", "1"))

            self._session = ort.InferenceSession(
                str(self.model_path),
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
            input_meta = self._session.get_inputs()[0]
            self._input_name = input_meta.name
            self._output_names = [output.name for output in self._session.get_outputs()]

            if self._input_size is None:
                shape = input_meta.shape
                dims = [dim for dim in shape if isinstance(dim, int)]
                self._input_size = dims[-1] if dims else 640

            # Diagnostic: log actual output shapes so format issues are visible
            try:
                from loguru import logger
                out_info = [(o.name, o.shape) for o in self._session.get_outputs()]
                logger.info(f"AI model output tensors: {out_info}")
            except Exception:
                pass

    def predict_image_bytes(
        self,
        image_bytes: bytes,
        confidence_threshold: Optional[float] = None,
        class_ids: Optional[Sequence[int]] = None,
    ) -> Dict[str, Any]:
        self.load()
        cv2, np = self._imports()

        image_array = np.frombuffer(image_bytes, dtype=np.uint8)
        image = cv2.imdecode(image_array, cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError("Uploaded file is not a valid image")

        started = time.perf_counter()
        tensor, ratio, padding = self._preprocess(image, cv2, np)
        outputs = self._session.run(self._output_names, {self._input_name: tensor})
        detections = self._postprocess(
            outputs=outputs,
            original_shape=image.shape[:2],
            ratio=ratio,
            padding=padding,
            confidence_threshold=confidence_threshold or self.confidence_threshold,
            class_ids=class_ids,
            cv2=cv2,
            np=np,
        )
        latency_ms = round((time.perf_counter() - started) * 1000, 2)

        return {
            "model_path": str(self.model_path),
            "image": {"width": int(image.shape[1]), "height": int(image.shape[0])},
            "latency_ms": latency_ms,
            "count": len(detections),
            "detections": [d.__dict__ for d in detections],
        }

    @staticmethod
    def _imports():
        try:
            import cv2
            import numpy as np
        except ImportError as exc:
            raise RuntimeError(
                "opencv-python-headless and numpy are required. Install dependencies with: pip install -r requirements.txt"
            ) from exc
        return cv2, np

    def _preprocess(self, image, cv2, np) -> Tuple[Any, float, Tuple[float, float]]:
        input_size = int(self._input_size or 640)
        height, width = image.shape[:2]
        scale = min(input_size / height, input_size / width)
        resized_width, resized_height = int(round(width * scale)), int(round(height * scale))
        resized = cv2.resize(image, (resized_width, resized_height), interpolation=cv2.INTER_LINEAR)

        pad_x = (input_size - resized_width) / 2
        pad_y = (input_size - resized_height) / 2
        left, right = int(round(pad_x - 0.1)), int(round(pad_x + 0.1))
        top, bottom = int(round(pad_y - 0.1)), int(round(pad_y + 0.1))
        padded = cv2.copyMakeBorder(resized, top, bottom, left, right, cv2.BORDER_CONSTANT, value=(114, 114, 114))

        rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)
        tensor = rgb.transpose(2, 0, 1)
        tensor = np.ascontiguousarray(tensor, dtype=np.float32) / 255.0
        return tensor[None, ...], scale, (pad_x, pad_y)

    def _postprocess(
        self,
        outputs,
        original_shape: Tuple[int, int],
        ratio: float,
        padding: Tuple[float, float],
        confidence_threshold: float,
        class_ids: Optional[Sequence[int]],
        cv2,
        np,
    ) -> List[Detection]:
        predictions = np.squeeze(outputs[0])
        if predictions.ndim == 1:
            predictions = predictions.reshape(1, -1)
        if predictions.ndim != 2:
            predictions = predictions.reshape(-1, predictions.shape[-1])
        if predictions.shape[0] < predictions.shape[1] and predictions.shape[0] in (5, 6, 84, 85):
            predictions = predictions.T

        try:
            from loguru import logger as _log
            score_col = predictions[:, -1]
            top_k = min(3, len(predictions))
            top_idx = np.argsort(score_col)[-top_k:][::-1]
            _log.debug(
                f"AI postprocess: shape={predictions.shape}, "
                f"max_score={float(score_col.max()):.4f}, "
                f"threshold={confidence_threshold}, "
                f"top-{top_k} [cx,cy,w,h,score]={predictions[top_idx].round(2).tolist()}"
            )
        except Exception:
            pass

        if predictions.shape[1] < 5:
            return []

        boxes, scores, classes = self._split_predictions(predictions, np)
        if len(boxes) and float(np.max(boxes)) <= 1.0:
            boxes = boxes * float(self._input_size or 640)
        mask = scores >= confidence_threshold
        if class_ids is not None:
            class_mask = np.isin(classes, np.array(class_ids, dtype=np.int64))
            mask = mask & class_mask

        boxes, scores, classes = boxes[mask], scores[mask], classes[mask]
        if len(boxes) == 0:
            return []

        boxes = self._xywh_to_xyxy(boxes, np)
        pad_x, pad_y = padding
        boxes -= np.array([pad_x, pad_y, pad_x, pad_y], dtype=np.float32)
        boxes /= ratio
        orig_h, orig_w = original_shape
        boxes[:, [0, 2]] = np.clip(boxes[:, [0, 2]], 0, orig_w)
        boxes[:, [1, 3]] = np.clip(boxes[:, [1, 3]], 0, orig_h)

        nms_boxes = [[float(x1), float(y1), float(x2 - x1), float(y2 - y1)] for x1, y1, x2, y2 in boxes]
        indices = cv2.dnn.NMSBoxes(nms_boxes, scores.astype(float).tolist(), confidence_threshold, self.iou_threshold)
        if len(indices) == 0:
            return []

        return [
            Detection(
                class_id=int(classes[i]),
                class_name=COCO_CLASS_NAMES[int(classes[i])] if int(classes[i]) < len(COCO_CLASS_NAMES) else str(int(classes[i])),
                confidence=round(float(scores[i]), 4),
                bbox=[round(float(value), 2) for value in boxes[i]],
            )
            for i in np.array(indices).flatten()
        ]

    @staticmethod
    def _split_predictions(predictions, np):
        if predictions.shape[1] == 6:
            return predictions[:, :4].astype(np.float32), predictions[:, 4].astype(np.float32), predictions[:, 5].astype(np.int64)

        if predictions.shape[1] == 5:
            # Single-class model: [x, y, w, h, score] — class is always 0 (person)
            scores = predictions[:, 4].astype(np.float32)
            # Auto-detect raw logits: if all scores are near 0 but bbox coords look
            # valid (> 1.0 px), the model was exported without sigmoid activation.
            boxes_raw = predictions[:, :4]
            if float(scores.max()) < 0.01 and float(np.abs(boxes_raw).max()) > 1.0:
                from loguru import logger as _log
                _log.warning(
                    "AI: scores near-zero but bbox coords look valid — "
                    "applying sigmoid (model exported without activation)"
                )
                scores = 1.0 / (1.0 + np.exp(-scores.astype(np.float64))).astype(np.float32)
            classes = np.zeros(len(scores), dtype=np.int64)
            return predictions[:, :4].astype(np.float32), scores, classes

        if predictions.shape[1] == 85:
            objectness = predictions[:, 4].astype(np.float32)
            class_scores = predictions[:, 5:] * objectness[:, None]
        else:
            class_scores = predictions[:, 4:]

        classes = np.argmax(class_scores, axis=1).astype(np.int64)
        scores = class_scores[np.arange(class_scores.shape[0]), classes].astype(np.float32)
        return predictions[:, :4].astype(np.float32), scores, classes

    @staticmethod
    def _xywh_to_xyxy(boxes, np):
        converted = boxes.copy()
        converted[:, 0] = boxes[:, 0] - boxes[:, 2] / 2
        converted[:, 1] = boxes[:, 1] - boxes[:, 3] / 2
        converted[:, 2] = boxes[:, 0] + boxes[:, 2] / 2
        converted[:, 3] = boxes[:, 1] + boxes[:, 3] / 2
        return converted


ai_inference_service = AIInferenceService()
