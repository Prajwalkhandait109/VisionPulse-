"""
Schedule-based restriction config and alerts.

A ScheduleConfig defines a restricted time window (e.g. 21:00–07:00).
When any AI event arrives during that window for a matching camera,
a ScheduleAlert is auto-created (one per camera per event, no dedup spam).

Trigger logic lives in ai_events_transactions.py → create_ai_event().
"""
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from typing import List, Optional
from loguru import logger

from src.db.database import get_db
from src.db.models import ScheduleAlert, ScheduleConfig

router = APIRouter()

IST = timezone(timedelta(hours=5, minutes=30))


# ── Pydantic schemas ──────────────────────────────────────────

class ScheduleConfigCreate(BaseModel):
    name: str = Field(..., description="e.g. Night Restriction")
    start_time: str = Field(..., description="HH:MM or HH:MM:SS — restriction start")
    end_time: str = Field(..., description="HH:MM or HH:MM:SS — restriction end")
    days: List[int] = Field(default_factory=lambda: [0,1,2,3,4,5,6], description="Days: 0=Mon … 6=Sun")
    camera_ids: List[int] = Field(default_factory=list, description="Empty = all cameras")
    enabled: bool = True


class ScheduleConfigUpdate(BaseModel):
    name: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    days: Optional[List[int]] = None
    camera_ids: Optional[List[int]] = None
    enabled: Optional[bool] = None


class ScheduleConfigResponse(BaseModel):
    schedule_id: int
    name: str
    start_time: str
    end_time: str
    days: List[int]
    camera_ids: List[int]
    enabled: bool
    created_time: datetime
    updated_time: Optional[datetime]

    class Config:
        from_attributes = True


class ScheduleAlertResponse(BaseModel):
    alert_id: int
    schedule_id: Optional[int]
    camera_id: int
    camera_code: Optional[str]
    ai_event_code: Optional[str]
    schedule_name: Optional[str]
    resolved: bool
    created_time: datetime
    resolved_time: Optional[datetime]

    class Config:
        from_attributes = True


# ── Schedule config CRUD ─────────────────────────────────────

@router.post("/schedule-configs/", response_model=ScheduleConfigResponse, status_code=201)
async def create_schedule(data: ScheduleConfigCreate, db: Session = Depends(get_db)):
    try:
        sc = ScheduleConfig(**data.dict())
        db.add(sc)
        db.commit()
        db.refresh(sc)
        logger.info(f"Schedule config created: {sc.name}")
        return sc
    except Exception as exc:
        db.rollback()
        logger.error(f"Error creating schedule: {exc}")
        raise HTTPException(status_code=500, detail="Failed to create schedule")


@router.get("/schedule-configs/", response_model=List[ScheduleConfigResponse])
async def get_schedules(db: Session = Depends(get_db)):
    return db.query(ScheduleConfig).order_by(ScheduleConfig.schedule_id).all()


@router.get("/schedule-configs/{schedule_id}", response_model=ScheduleConfigResponse)
async def get_schedule(schedule_id: int, db: Session = Depends(get_db)):
    sc = db.query(ScheduleConfig).filter(ScheduleConfig.schedule_id == schedule_id).first()
    if not sc:
        raise HTTPException(status_code=404, detail="Schedule not found")
    return sc


@router.put("/schedule-configs/{schedule_id}", response_model=ScheduleConfigResponse)
async def update_schedule(schedule_id: int, data: ScheduleConfigUpdate, db: Session = Depends(get_db)):
    sc = db.query(ScheduleConfig).filter(ScheduleConfig.schedule_id == schedule_id).first()
    if not sc:
        raise HTTPException(status_code=404, detail="Schedule not found")
    try:
        for k, v in data.dict(exclude_unset=True).items():
            setattr(sc, k, v)
        db.commit()
        db.refresh(sc)
        return sc
    except Exception as exc:
        db.rollback()
        logger.error(f"Error updating schedule {schedule_id}: {exc}")
        raise HTTPException(status_code=500, detail="Failed to update schedule")


@router.delete("/schedule-configs/{schedule_id}")
async def delete_schedule(schedule_id: int, db: Session = Depends(get_db)):
    sc = db.query(ScheduleConfig).filter(ScheduleConfig.schedule_id == schedule_id).first()
    if not sc:
        raise HTTPException(status_code=404, detail="Schedule not found")
    try:
        db.delete(sc)
        db.commit()
        return {"message": f"Schedule {schedule_id} deleted"}
    except Exception as exc:
        db.rollback()
        logger.error(f"Error deleting schedule {schedule_id}: {exc}")
        raise HTTPException(status_code=500, detail="Failed to delete schedule")


# ── Schedule alert routes ────────────────────────────────────

@router.get("/schedule-alerts/", response_model=List[ScheduleAlertResponse])
async def get_schedule_alerts(
    resolved: Optional[bool] = Query(None),
    camera_id: Optional[int] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db),
):
    q = db.query(ScheduleAlert)
    if resolved is not None:
        q = q.filter(ScheduleAlert.resolved == resolved)
    if camera_id:
        q = q.filter(ScheduleAlert.camera_id == camera_id)
    return q.order_by(ScheduleAlert.created_time.desc()).limit(limit).all()


@router.post("/schedule-alerts/{alert_id}/resolve", response_model=ScheduleAlertResponse)
async def resolve_schedule_alert(alert_id: int, db: Session = Depends(get_db)):
    alert = db.query(ScheduleAlert).filter(ScheduleAlert.alert_id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Schedule alert not found")
    try:
        alert.resolved = True
        alert.resolved_time = datetime.now(IST).replace(tzinfo=None)
        db.commit()
        db.refresh(alert)
        return alert
    except Exception as exc:
        db.rollback()
        logger.error(f"Error resolving schedule alert {alert_id}: {exc}")
        raise HTTPException(status_code=500, detail="Failed to resolve schedule alert")
