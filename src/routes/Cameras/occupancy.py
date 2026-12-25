"""
Occupancy Logic — per-camera tracking.

Two INDEPENDENT AI services:

  IN_OUT_COUNT    → line-crossing events → shows IN count + OUT count
                    Does NOT generate occupancy alerts.

  OCCUPANCY_ALERT → live snapshot + YOLO headcount (via headcount_worker.py)
                    Reads current_headcount from CameraConfig.additional_info.
                    Fires/resolves alerts based on headcount vs max_occupancy.
                    Does NOT depend on IN/OUT events at all.

If a camera has both: both are shown independently.
If a camera has neither: all zeros, no logic runs.
"""
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session
from typing import List, Optional
from loguru import logger

from src.db.database import get_db
from src.db.models import AIEventsTransactions, CameraConfig, Cameras, OccupancyAlert
from src.services.ai_service_mapping import camera_has_ai_service
from src.services.headcount_worker import get_headcount

router = APIRouter()

IST = timezone(timedelta(hours=5, minutes=30))


def _today_ist():
    now = datetime.now(IST).replace(tzinfo=None)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


# ── Pydantic schemas ──────────────────────────────────────────

class CameraOccupancy(BaseModel):
    camera_id: int
    camera_code: str
    camera_name: str
    # IN_OUT_COUNT fields (only populated if camera has IN_OUT_COUNT)
    in_count: int = 0
    out_count: int = 0
    # OCCUPANCY_ALERT fields (only populated if camera has OCCUPANCY_ALERT)
    occupancy: int = 0          # live headcount from YOLO
    max_occupancy: int = 20
    is_breached: bool = False
    active_alert_id: Optional[int] = None
    # Service flags — tell the UI what to render
    has_in_out: bool = False
    has_occupancy_service: bool = False

    class Config:
        from_attributes = True


class OccupancyAlertResponse(BaseModel):
    alert_id: int
    camera_id: int
    camera_code: Optional[str]
    occupancy: int
    max_occupancy: int
    resolved: bool
    created_time: datetime
    resolved_time: Optional[datetime]

    class Config:
        from_attributes = True


# ── Helpers ───────────────────────────────────────────────────

def _count_line_events(db: Session, camera_id: int, direction: str) -> int:
    """
    Count IN_OUT_COUNT line-crossing events for a camera since midnight IST.
    Only used for cameras with IN_OUT_COUNT service.
    """
    today = _today_ist()
    return (
        db.query(func.count(AIEventsTransactions.event_id))
        .filter(
            AIEventsTransactions.camera_id == camera_id,
            AIEventsTransactions.ai_event_code.ilike(f"%{direction}"),
            AIEventsTransactions.created_time >= today,
        )
        .scalar() or 0
    )


def _get_live_headcount(camera_id: int) -> int:
    """
    Read the latest headcount written by headcount_worker into its
    in-memory dict. Returns 0 until the first poll completes (~30s).
    No DB column required.
    """
    return get_headcount(camera_id)


def _get_active_alert(db: Session, camera_id: int) -> Optional[OccupancyAlert]:
    return (
        db.query(OccupancyAlert)
        .filter(OccupancyAlert.camera_id == camera_id, OccupancyAlert.resolved == False)
        .order_by(OccupancyAlert.created_time.desc())
        .first()
    )


# ── Routes ────────────────────────────────────────────────────

@router.get("/occupancy/", response_model=List[CameraOccupancy])
async def get_all_occupancy(db: Session = Depends(get_db)):
    """Return current occupancy data for every active camera."""
    cameras = db.query(Cameras).filter(Cameras.is_deleted == False).all()
    result = []

    for cam in cameras:
        cfg = db.query(CameraConfig).filter(CameraConfig.camera_id == cam.camera_id).first()
        max_occ = (cfg.max_occupancy if cfg else None) or 20

        has_in_out  = camera_has_ai_service(db, cam.camera_id, "IN_OUT_COUNT")
        has_occupancy = camera_has_ai_service(db, cam.camera_id, "OCCUPANCY_ALERT")

        # ── IN_OUT_COUNT: line-crossing events ──────────────────────────────
        # Completely independent — just count events from the DB.
        in_count  = _count_line_events(db, cam.camera_id, "IN")  if has_in_out else 0
        out_count = _count_line_events(db, cam.camera_id, "OUT") if has_in_out else 0

        # ── OCCUPANCY_ALERT: live headcount from YOLO worker ────────────────
        # Completely independent — reads headcount written by headcount_worker.py.
        # Does NOT use IN/OUT events at all.
        occupancy    = _get_live_headcount(cam.camera_id) if has_occupancy else 0
        is_breached  = has_occupancy and (occupancy > max_occ)
        active_alert = _get_active_alert(db, cam.camera_id) if has_occupancy else None

        # Alert auto-management: in case the worker missed a boundary cycle
        if has_occupancy:
            if is_breached and not active_alert:
                alert = OccupancyAlert(
                    camera_id=cam.camera_id,
                    camera_code=cam.camera_code,
                    occupancy=occupancy,
                    max_occupancy=max_occ,
                )
                db.add(alert)
                db.commit()
                db.refresh(alert)
                active_alert = alert
                logger.warning(
                    f"Occupancy breach (occupancy API): {cam.camera_code} — {occupancy}/{max_occ}"
                )
            elif not is_breached and active_alert:
                active_alert.resolved = True
                active_alert.resolved_time = datetime.now(IST).replace(tzinfo=None)
                db.commit()
                active_alert = None

        result.append(CameraOccupancy(
            camera_id=cam.camera_id,
            camera_code=cam.camera_code or "",
            camera_name=cam.camera_name or "",
            in_count=in_count,
            out_count=out_count,
            occupancy=occupancy,
            max_occupancy=max_occ,
            is_breached=is_breached,
            active_alert_id=active_alert.alert_id if active_alert else None,
            has_in_out=has_in_out,
            has_occupancy_service=has_occupancy,
        ))

    return result


@router.get("/occupancy/{camera_id}", response_model=CameraOccupancy)
async def get_camera_occupancy(camera_id: int, db: Session = Depends(get_db)):
    cam = db.query(Cameras).filter(
        Cameras.camera_id == camera_id, Cameras.is_deleted == False
    ).first()
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")

    cfg = db.query(CameraConfig).filter(CameraConfig.camera_id == camera_id).first()
    max_occ = (cfg.max_occupancy if cfg else None) or 20

    has_in_out    = camera_has_ai_service(db, camera_id, "IN_OUT_COUNT")
    has_occupancy = camera_has_ai_service(db, camera_id, "OCCUPANCY_ALERT")

    # IN_OUT_COUNT — line-crossing events
    in_count  = _count_line_events(db, camera_id, "IN")  if has_in_out else 0
    out_count = _count_line_events(db, camera_id, "OUT") if has_in_out else 0

    # OCCUPANCY_ALERT — live headcount from YOLO worker (in-memory, no DB needed)
    occupancy    = _get_live_headcount(camera_id) if has_occupancy else 0
    is_breached  = has_occupancy and (occupancy > max_occ)
    active_alert = _get_active_alert(db, camera_id) if has_occupancy else None

    if has_occupancy:
        if is_breached and not active_alert:
            alert = OccupancyAlert(
                camera_id=camera_id,
                camera_code=cam.camera_code,
                occupancy=occupancy,
                max_occupancy=max_occ,
            )
            db.add(alert)
            db.commit()
            db.refresh(alert)
            active_alert = alert
        elif not is_breached and active_alert:
            active_alert.resolved = True
            active_alert.resolved_time = datetime.now(IST).replace(tzinfo=None)
            db.commit()
            active_alert = None

    return CameraOccupancy(
        camera_id=cam.camera_id,
        camera_code=cam.camera_code or "",
        camera_name=cam.camera_name or "",
        in_count=in_count,
        out_count=out_count,
        occupancy=occupancy,
        max_occupancy=max_occ,
        is_breached=is_breached,
        active_alert_id=active_alert.alert_id if active_alert else None,
        has_in_out=has_in_out,
        has_occupancy_service=has_occupancy,
    )


@router.get("/occupancy-alerts/", response_model=List[OccupancyAlertResponse])
async def get_occupancy_alerts(
    resolved: Optional[bool] = Query(None),
    camera_id: Optional[int] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db),
):
    query = db.query(OccupancyAlert)
    if resolved is not None:
        query = query.filter(OccupancyAlert.resolved == resolved)
    if camera_id:
        query = query.filter(OccupancyAlert.camera_id == camera_id)
    return query.order_by(OccupancyAlert.created_time.desc()).limit(limit).all()


@router.post("/occupancy-alerts/{alert_id}/resolve", response_model=OccupancyAlertResponse)
async def resolve_alert(alert_id: int, db: Session = Depends(get_db)):
    alert = db.query(OccupancyAlert).filter(OccupancyAlert.alert_id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    alert.resolved = True
    alert.resolved_time = datetime.now(IST).replace(tzinfo=None)
    db.commit()
    db.refresh(alert)
    return alert
