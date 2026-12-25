from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified
from typing import List
from loguru import logger

from src.db.database import get_db
from src.db.models import PanelInfo
from .panel_model import PanelInfoCreate, PanelInfoUpdate, PanelInfoResponse

router = APIRouter()


@router.post("/panels/", response_model=PanelInfoResponse, status_code=status.HTTP_201_CREATED)
async def create_panel(panel: PanelInfoCreate, db: Session = Depends(get_db)):
    try:
        existing = db.query(PanelInfo).filter(PanelInfo.panel_number == panel.panel_number).first()
        if existing:
            raise HTTPException(status_code=400, detail=f"Panel number '{panel.panel_number}' already exists")

        db_panel = PanelInfo(**panel.dict())
        db.add(db_panel)
        db.commit()
        db.refresh(db_panel)
        logger.info(f"Panel created: {db_panel.panel_id}")
        return db_panel
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error creating panel: {e}")
        raise HTTPException(status_code=500, detail="Failed to create panel")


@router.get("/panels/", response_model=List[PanelInfoResponse])
async def get_panels(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    include_deleted: bool = Query(False),
    db: Session = Depends(get_db),
):
    try:
        query = db.query(PanelInfo)
        if not include_deleted:
            query = query.filter(PanelInfo.is_deleted == False)
        panels = query.offset(skip).limit(limit).all()
        return panels
    except Exception as e:
        logger.error(f"Error fetching panels: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch panels")


@router.get("/panels/{panel_id}", response_model=PanelInfoResponse)
async def get_panel(panel_id: int, db: Session = Depends(get_db)):
    try:
        panel = db.query(PanelInfo).filter(PanelInfo.panel_id == panel_id).first()
        if not panel:
            raise HTTPException(status_code=404, detail="Panel not found")
        return panel
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching panel {panel_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to fetch panel")


@router.put("/panels/{panel_id}", response_model=PanelInfoResponse)
async def update_panel(panel_id: int, panel: PanelInfoUpdate, db: Session = Depends(get_db)):
    try:
        db_panel = db.query(PanelInfo).filter(PanelInfo.panel_id == panel_id).first()
        if not db_panel:
            raise HTTPException(status_code=404, detail="Panel not found")

        update_data = panel.dict(exclude_unset=True)
        for key, value in update_data.items():
            setattr(db_panel, key, value)
            if key == "hardware_info":
                flag_modified(db_panel, "hardware_info")

        db.commit()
        db.refresh(db_panel)
        return db_panel
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error updating panel {panel_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to update panel")


@router.delete("/panels/{panel_id}")
async def delete_panel(panel_id: int, hard_delete: bool = Query(False), db: Session = Depends(get_db)):
    try:
        db_panel = db.query(PanelInfo).filter(PanelInfo.panel_id == panel_id).first()
        if not db_panel:
            raise HTTPException(status_code=404, detail="Panel not found")

        if hard_delete:
            db.delete(db_panel)
        else:
            db_panel.is_deleted = True

        db.commit()
        return {"message": f"Panel {panel_id} deleted"}
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error deleting panel {panel_id}: {e}")
        raise HTTPException(status_code=500, detail="Failed to delete panel")
