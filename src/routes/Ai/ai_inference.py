from typing import List, Optional

from fastapi import APIRouter, File, HTTPException, Query, UploadFile, status
from loguru import logger

from src.services.ai_inference import ai_inference_service
from .ai_inference_models import InferenceResponse, InferenceStatusResponse

# public_router — no auth, registered publicly in all_routes.py
public_router = APIRouter(prefix="/ai-inference", tags=["ai-inference"])

# router — requires JWT, registered under _auth_dep in all_routes.py
router = APIRouter(prefix="/ai-inference", tags=["ai-inference"])


@public_router.get("/status", response_model=InferenceStatusResponse)
async def get_inference_status():
    """
    Return AI model path, existence, and load state.
    Public endpoint — no authentication required.
    """
    try:
        return ai_inference_service.status()
    except Exception as exc:
        logger.error(f"AI inference status failed: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/detect", response_model=InferenceResponse, status_code=status.HTTP_200_OK)
async def detect_objects(
    image: UploadFile = File(...),
    confidence: Optional[float] = Query(None, ge=0.0, le=1.0),
    class_ids: Optional[List[int]] = Query(None),
):
    """Run object detection on an uploaded image using the local ONNX model."""
    if not image.content_type or not image.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Upload an image file")

    try:
        image_bytes = await image.read()
        return ai_inference_service.predict_image_bytes(
            image_bytes=image_bytes,
            confidence_threshold=confidence,
            class_ids=class_ids,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        logger.exception(f"AI inference failed: {exc}")
        raise HTTPException(status_code=500, detail="AI inference failed")
