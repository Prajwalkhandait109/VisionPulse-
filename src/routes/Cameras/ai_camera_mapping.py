from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List
from loguru import logger

from src.db.database import get_db
from src.db.models import AICameraMapping, Cameras, AIServices, CloudIntegrationDetails
from .ai_camera_mapping_model import AICameraMappingCreate, AICameraMappingUpdate, AICameraMappingResponse

router = APIRouter()


@router.post("/ai-camera-mappings/", response_model=AICameraMappingResponse, status_code=status.HTTP_201_CREATED)
async def create_ai_camera_mapping(mapping: AICameraMappingCreate, db: Session = Depends(get_db)):
    try:
        camera = db.query(Cameras).filter(Cameras.camera_id == mapping.camera_id).first()
        if not camera:
            raise HTTPException(status_code=404, detail="Camera not found")

        ai_service = db.query(AIServices).filter(AIServices.ai_id == mapping.ai_id).first()
        if not ai_service:
            raise HTTPException(status_code=404, detail="AI service not found")

        if mapping.cloud_details_id is not None:
            cloud = db.query(CloudIntegrationDetails).filter(
                CloudIntegrationDetails.cloud_details_id == mapping.cloud_details_id
            ).first()
            if not cloud:
                raise HTTPException(status_code=404, detail="Cloud integration details not found")

        existing = db.query(AICameraMapping).filter(
            AICameraMapping.camera_id == mapping.camera_id,
            AICameraMapping.ai_id == mapping.ai_id,
        ).first()
        if existing:
            raise HTTPException(status_code=400, detail=f"AI service {mapping.ai_id} already assigned to camera {mapping.camera_id}")

        db_mapping = AICameraMapping(**mapping.dict())
        db.add(db_mapping)
        db.commit()
        db.refresh(db_mapping)
        logger.info(f"AI camera mapping created: {db_mapping.ai_cam_map_id}")
        return db_mapping
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error creating AI camera mapping: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/ai-camera-mappings/", response_model=List[AICameraMappingResponse])
async def get_ai_camera_mappings(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    try:
        mappings = db.query(AICameraMapping).offset(skip).limit(limit).all()
        return mappings
    except Exception as e:
        logger.error(f"Error fetching AI camera mappings: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/ai-camera-mappings/by-camera/{camera_id}", response_model=List[AICameraMappingResponse])
async def get_mappings_by_camera(camera_id: int, db: Session = Depends(get_db)):
    try:
        mappings = db.query(AICameraMapping).filter(AICameraMapping.camera_id == camera_id).all()
        return mappings
    except Exception as e:
        logger.error(f"Error fetching mappings for camera {camera_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/ai-camera-mappings/{mapping_id}", response_model=AICameraMappingResponse)
async def get_ai_camera_mapping(mapping_id: int, db: Session = Depends(get_db)):
    try:
        mapping = db.query(AICameraMapping).filter(AICameraMapping.ai_cam_map_id == mapping_id).first()
        if not mapping:
            raise HTTPException(status_code=404, detail="AI camera mapping not found")
        return mapping
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching AI camera mapping {mapping_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.put("/ai-camera-mappings/{mapping_id}", response_model=AICameraMappingResponse)
async def update_ai_camera_mapping(mapping_id: int, mapping: AICameraMappingUpdate, db: Session = Depends(get_db)):
    try:
        db_mapping = db.query(AICameraMapping).filter(AICameraMapping.ai_cam_map_id == mapping_id).first()
        if not db_mapping:
            raise HTTPException(status_code=404, detail="AI camera mapping not found")

        update_data = mapping.dict(exclude_unset=True)
        for key, value in update_data.items():
            setattr(db_mapping, key, value)

        db.commit()
        db.refresh(db_mapping)
        return db_mapping
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error updating AI camera mapping {mapping_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.delete("/ai-camera-mappings/{mapping_id}")
async def delete_ai_camera_mapping(mapping_id: int, db: Session = Depends(get_db)):
    try:
        db_mapping = db.query(AICameraMapping).filter(AICameraMapping.ai_cam_map_id == mapping_id).first()
        if not db_mapping:
            raise HTTPException(status_code=404, detail="AI camera mapping not found")

        db.delete(db_mapping)
        db.commit()
        return {"message": f"AI camera mapping {mapping_id} deleted"}
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error deleting AI camera mapping {mapping_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.patch("/ai-camera-mappings/{mapping_id}/cloud-push")
async def toggle_cloud_push(mapping_id: int, enabled: bool, db: Session = Depends(get_db)):
    try:
        db_mapping = db.query(AICameraMapping).filter(AICameraMapping.ai_cam_map_id == mapping_id).first()
        if not db_mapping:
            raise HTTPException(status_code=404, detail="AI camera mapping not found")

        db_mapping.cloud_push_enabled = enabled
        db.commit()
        db.refresh(db_mapping)
        return db_mapping
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error toggling cloud push for mapping {mapping_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")
