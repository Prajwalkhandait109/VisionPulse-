from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List
from loguru import logger

from src.db.database import get_db
from src.db.models import AIEventMapping
from .ai_event_mapping_model import AIEventMappingCreate, AIEventMappingUpdate, AIEventMappingResponse

router = APIRouter()


@router.post("/ai-event-mappings/", response_model=AIEventMappingResponse, status_code=status.HTTP_201_CREATED)
async def create_ai_event_mapping(mapping: AIEventMappingCreate, db: Session = Depends(get_db)):
    try:
        db_mapping = AIEventMapping(**mapping.dict())
        db.add(db_mapping)
        db.commit()
        db.refresh(db_mapping)
        logger.info(f"AI event mapping created: {db_mapping.ai_event_map_id}")
        return db_mapping
    except Exception as e:
        db.rollback()
        logger.error(f"Error creating AI event mapping: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/ai-event-mappings/", response_model=List[AIEventMappingResponse])
async def get_ai_event_mappings(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    try:
        mappings = db.query(AIEventMapping).offset(skip).limit(limit).all()
        return mappings
    except Exception as e:
        logger.error(f"Error fetching AI event mappings: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/ai-event-mappings/by-ai/{ai_id}", response_model=List[AIEventMappingResponse])
async def get_mappings_by_ai(ai_id: int, db: Session = Depends(get_db)):
    try:
        mappings = db.query(AIEventMapping).filter(AIEventMapping.ai_id == ai_id).all()
        return mappings
    except Exception as e:
        logger.error(f"Error fetching AI event mappings for AI {ai_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/ai-event-mappings/{mapping_id}", response_model=AIEventMappingResponse)
async def get_ai_event_mapping(mapping_id: int, db: Session = Depends(get_db)):
    try:
        mapping = db.query(AIEventMapping).filter(AIEventMapping.ai_event_map_id == mapping_id).first()
        if not mapping:
            raise HTTPException(status_code=404, detail="AI event mapping not found")
        return mapping
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching AI event mapping {mapping_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.put("/ai-event-mappings/{mapping_id}", response_model=AIEventMappingResponse)
async def update_ai_event_mapping(mapping_id: int, mapping: AIEventMappingUpdate, db: Session = Depends(get_db)):
    try:
        db_mapping = db.query(AIEventMapping).filter(AIEventMapping.ai_event_map_id == mapping_id).first()
        if not db_mapping:
            raise HTTPException(status_code=404, detail="AI event mapping not found")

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
        logger.error(f"Error updating AI event mapping {mapping_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.delete("/ai-event-mappings/{mapping_id}")
async def delete_ai_event_mapping(mapping_id: int, db: Session = Depends(get_db)):
    try:
        db_mapping = db.query(AIEventMapping).filter(AIEventMapping.ai_event_map_id == mapping_id).first()
        if not db_mapping:
            raise HTTPException(status_code=404, detail="AI event mapping not found")

        db.delete(db_mapping)
        db.commit()
        return {"message": f"AI event mapping {mapping_id} deleted"}
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error deleting AI event mapping {mapping_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")
