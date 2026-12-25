"""
Zone Alert routes.

ZoneAlerts are created automatically when an AI event is received for a
camera that has at least one restricted zone configured.

Trigger logic lives in ai_events_transactions.py → create_ai_event().
"""
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session
from typing import List, Optional
from loguru import logger

from src.db.database import get_db
from src.db.models import ZoneAlert

router = APIRouter()

IST = timezone(timedelta(hours=5, minutes=30))


class ZoneAlertResponse(BaseModel):
    alert_id: int
    camera_id: int
    camera_code: Optional[str]
    zone_name: Optional[str]
    ai_event_code: Optional[str]
    resolved: bool
    created_time: datetime
    resolved_time: Optional[datetime]

    class Config:
        from_attributes = True


@router.get("/zone-alerts/", response_model=List[ZoneAlertResponse])
async def get_zone_alerts(
    resolved: Optional[bool] = Query(None),
    camera_id: Optional[int] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db),
):
    q = db.query(ZoneAlert)
    if resolved is not None:
        q = q.filter(ZoneAlert.resolved == resolved)
    if camera_id:
        q = q.filter(ZoneAlert.camera_id == camera_id)
    return q.order_by(ZoneAlert.created_time.desc()).limit(limit).all()


@router.post("/zone-alerts/{alert_id}/resolve", response_model=ZoneAlertResponse)
async def resolve_zone_alert(alert_id: int, db: Session = Depends(get_db)):
    alert = db.query(ZoneAlert).filter(ZoneAlert.alert_id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Zone alert not found")
    try:
        alert.resolved = True
        alert.resolved_time = datetime.now(IST).replace(tzinfo=None)
        db.commit()
        db.refresh(alert)
        return alert
    except Exception as exc:
        db.rollback()
        logger.error(f"Error resolving zone alert {alert_id}: {exc}")
        raise HTTPException(status_code=500, detail="Failed to resolve zone alert")


@router.delete("/zone-alerts/{alert_id}")
async def delete_zone_alert(alert_id: int, db: Session = Depends(get_db)):
    alert = db.query(ZoneAlert).filter(ZoneAlert.alert_id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Zone alert not found")
    try:
        db.delete(alert)
        db.commit()
        return {"message": f"Zone alert {alert_id} deleted"}
    except Exception as exc:
        db.rollback()
        logger.error(f"Error deleting zone alert {alert_id}: {exc}")
        raise HTTPException(status_code=500, detail="Failed to delete zone alert")
