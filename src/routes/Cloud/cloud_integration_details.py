from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List
from loguru import logger

from src.db.database import get_db
from src.db.models import CloudIntegrationDetails
from .cloud_integration_models import (
    CloudIntegrationDetailsCreate,
    CloudIntegrationDetailsUpdate,
    CloudIntegrationDetailsResponse,
)

router = APIRouter()


@router.post("/cloud-integrations/", response_model=CloudIntegrationDetailsResponse, status_code=status.HTTP_201_CREATED)
async def create_cloud_integration(cloud: CloudIntegrationDetailsCreate, db: Session = Depends(get_db)):
    try:
        db_cloud = CloudIntegrationDetails(**cloud.dict())
        db.add(db_cloud)
        db.commit()
        db.refresh(db_cloud)
        logger.info(f"Cloud integration created: {db_cloud.cloud_details_id}")
        return db_cloud
    except Exception as e:
        db.rollback()
        logger.error(f"Error creating cloud integration: {e}")
        raise HTTPException(status_code=500, detail="Failed to create cloud integration")


@router.get("/cloud-integrations/", response_model=List[CloudIntegrationDetailsResponse])
async def get_cloud_integrations(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    try:
        integrations = db.query(CloudIntegrationDetails).offset(skip).limit(limit).all()
        return integrations
    except Exception as e:
        logger.error(f"Error fetching cloud integrations: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch cloud integrations")


@router.get("/cloud-integrations/{cloud_id}", response_model=CloudIntegrationDetailsResponse)
async def get_cloud_integration(cloud_id: int, db: Session = Depends(get_db)):
    try:
        cloud = db.query(CloudIntegrationDetails).filter(
            CloudIntegrationDetails.cloud_details_id == cloud_id
        ).first()
        if not cloud:
            raise HTTPException(status_code=404, detail="Cloud integration not found")
        return cloud
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching cloud integration {cloud_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch cloud integration")


@router.put("/cloud-integrations/{cloud_id}", response_model=CloudIntegrationDetailsResponse)
async def update_cloud_integration(cloud_id: int, cloud: CloudIntegrationDetailsUpdate, db: Session = Depends(get_db)):
    try:
        db_cloud = db.query(CloudIntegrationDetails).filter(
            CloudIntegrationDetails.cloud_details_id == cloud_id
        ).first()
        if not db_cloud:
            raise HTTPException(status_code=404, detail="Cloud integration not found")

        update_data = cloud.dict(exclude_unset=True)
        for key, value in update_data.items():
            setattr(db_cloud, key, value)

        db.commit()
        db.refresh(db_cloud)
        return db_cloud
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error updating cloud integration {cloud_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to update cloud integration")


@router.delete("/cloud-integrations/{cloud_id}")
async def delete_cloud_integration(cloud_id: int, db: Session = Depends(get_db)):
    try:
        db_cloud = db.query(CloudIntegrationDetails).filter(
            CloudIntegrationDetails.cloud_details_id == cloud_id
        ).first()
        if not db_cloud:
            raise HTTPException(status_code=404, detail="Cloud integration not found")

        db.delete(db_cloud)
        db.commit()
        return {"message": f"Cloud integration {cloud_id} deleted"}
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error deleting cloud integration {cloud_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to delete cloud integration")
