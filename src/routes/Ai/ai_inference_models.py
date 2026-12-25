from typing import Any, Dict, List

from pydantic import BaseModel


class DetectionResponse(BaseModel):
    class_id: int
    class_name: str
    confidence: float
    bbox: List[float]


class InferenceImageInfo(BaseModel):
    width: int
    height: int


class InferenceResponse(BaseModel):
    model_path: str
    image: InferenceImageInfo
    latency_ms: float
    count: int
    detections: List[DetectionResponse]


class InferenceStatusResponse(BaseModel):
    model_path: str
    model_exists: bool
    loaded: bool
    input_size: int | None
    confidence_threshold: float
    iou_threshold: float


class LocalModelServiceResponse(BaseModel):
    ai_code: str
    ai_name: str
    ai_description: str
    additional_info: Dict[str, Any]
