from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from loguru import logger

from src.db.database import get_db
from src.db.models import Cameras, CameraConfig
from .camera_config_model import CameraConfigUpdate, CameraConfigResponse

router = APIRouter()


def _get_or_create_config(camera_id: int, db: Session) -> CameraConfig:
    config = db.query(CameraConfig).filter(CameraConfig.camera_id == camera_id).first()
    if not config:
        config = CameraConfig(camera_id=camera_id)
        db.add(config)
        try:
            db.commit()
            db.refresh(config)
        except Exception:
            db.rollback()
            raise
    return config


@router.get("/camera-config/{camera_id}", response_model=CameraConfigResponse)
async def get_camera_config(camera_id: int, db: Session = Depends(get_db)):
    try:
        camera = db.query(Cameras).filter(Cameras.camera_id == camera_id).first()
        if not camera:
            raise HTTPException(status_code=404, detail="Camera not found")
        config = _get_or_create_config(camera_id, db)
        return config
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching camera config for {camera_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch camera config")


@router.put("/camera-config/{camera_id}", response_model=CameraConfigResponse)
async def save_camera_config(camera_id: int, data: CameraConfigUpdate, db: Session = Depends(get_db)):
    try:
        camera = db.query(Cameras).filter(Cameras.camera_id == camera_id).first()
        if not camera:
            raise HTTPException(status_code=404, detail="Camera not found")

        config = _get_or_create_config(camera_id, db)
        update_data = data.dict(exclude_unset=True)
        for key, value in update_data.items():
            setattr(config, key, value)

        db.commit()
        db.refresh(config)
        logger.info(f"Camera config saved for camera {camera_id}")
        return config
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error saving camera config for {camera_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to save camera config")
