from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List
from loguru import logger

from src.db.database import get_db
from src.db.models import AIServices
from .ai_services_models import AIServicesCreate, AIServicesUpdate, AIServicesResponse

router = APIRouter()


@router.post("/ai-services/", response_model=AIServicesResponse, status_code=status.HTTP_201_CREATED)
async def create_ai_service(ai_service: AIServicesCreate, db: Session = Depends(get_db)):
    try:
        existing = db.query(AIServices).filter(AIServices.ai_code == ai_service.ai_code).first()
        if existing:
            raise HTTPException(status_code=400, detail=f"AI code '{ai_service.ai_code}' already exists")

        db_ai_service = AIServices(**ai_service.dict())
        db.add(db_ai_service)
        db.commit()
        db.refresh(db_ai_service)
        logger.info(f"AI service created: {db_ai_service.ai_id}")
        return db_ai_service
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error creating AI service: {e}")
        raise HTTPException(status_code=500, detail="Failed to create AI service")


@router.get("/ai-services/", response_model=List[AIServicesResponse])
async def get_ai_services(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    include_deleted: bool = Query(False),
    db: Session = Depends(get_db),
):
    try:
        query = db.query(AIServices)
        if not include_deleted:
            query = query.filter(AIServices.is_deleted == False)
        services = query.offset(skip).limit(limit).all()
        logger.info(f"Retrieved {len(services)} AI services")
        return services
    except Exception as e:
        logger.error(f"Error fetching AI services: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch AI services")


@router.get("/ai-services/{ai_id}", response_model=AIServicesResponse)
async def get_ai_service(ai_id: int, db: Session = Depends(get_db)):
    try:
        service = db.query(AIServices).filter(AIServices.ai_id == ai_id).first()
        if not service:
            raise HTTPException(status_code=404, detail="AI service not found")
        return service
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching AI service {ai_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch AI service")


@router.put("/ai-services/{ai_id}", response_model=AIServicesResponse)
async def update_ai_service(ai_id: int, ai_service: AIServicesUpdate, db: Session = Depends(get_db)):
    try:
        db_service = db.query(AIServices).filter(AIServices.ai_id == ai_id).first()
        if not db_service:
            raise HTTPException(status_code=404, detail="AI service not found")

        update_data = ai_service.dict(exclude_unset=True)
        for key, value in update_data.items():
            setattr(db_service, key, value)

        db.commit()
        db.refresh(db_service)
        return db_service
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error updating AI service {ai_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to update AI service")


@router.delete("/ai-services/{ai_id}")
async def delete_ai_service(ai_id: int, hard_delete: bool = Query(False), db: Session = Depends(get_db)):
    try:
        db_service = db.query(AIServices).filter(AIServices.ai_id == ai_id).first()
        if not db_service:
            raise HTTPException(status_code=404, detail="AI service not found")

        if hard_delete:
            db.delete(db_service)
        else:
            db_service.is_deleted = True

        db.commit()
        return {"message": f"AI service {ai_id} deleted"}
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error deleting AI service {ai_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to delete AI service")
