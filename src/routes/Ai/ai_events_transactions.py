from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import func
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime, timedelta, timezone
from loguru import logger

from src.db.database import get_db
from src.db.models import (
    AIEventsTransactions, AIEventMapping, AICameraMapping, AIServices, Cameras,
    CameraConfig, ZoneAlert, ScheduleConfig, ScheduleAlert,
)
from .ai_events_transaction_models import (
    AIEventsTransactionsCreate,
    AIEventsTransactionsUpdate,
    AIEventsTransactionsResponse,
    AIEventsTransactionsSummary,
    InOutEventCreate,
)

router = APIRouter()

IST = timezone(timedelta(hours=5, minutes=30))


def _ist_now() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


def _check_zone_alert(event: AIEventsTransactions, db: Session):
    """Create a ZoneAlert if the camera has restricted zones and the event is zone-related."""
    code = (event.ai_event_code or "").upper()
    if "ZONE" not in code and "INTRUSION" not in code and "RESTRICTED" not in code:
        return

    config = db.query(CameraConfig).filter(CameraConfig.camera_id == event.camera_id).first()
    if not config or not config.zones:
        return

    restricted_zones = [z for z in (config.zones or []) if isinstance(z, dict) and z.get("restricted")]
    if not restricted_zones:
        return

    zone_name = restricted_zones[0].get("name", "Restricted Zone")

    alert = ZoneAlert(
        camera_id=event.camera_id,
        camera_code=event.camera_code,
        zone_name=zone_name,
        ai_event_code=event.ai_event_code,
    )
    db.add(alert)
    logger.warning(f"Zone alert: camera {event.camera_code} — {zone_name} ({event.ai_event_code})")


def _check_schedule_alert(event: AIEventsTransactions, db: Session):
    """Create a ScheduleAlert if the event falls within any active restricted schedule window."""
    now = _ist_now()
    current_time = now.time()
    current_day = now.weekday()  # 0=Mon … 6=Sun

    schedules = db.query(ScheduleConfig).filter(ScheduleConfig.enabled == True).all()
    for sc in schedules:
        cam_ids = sc.camera_ids or []
        if cam_ids and event.camera_id not in cam_ids:
            continue

        days = sc.days if sc.days is not None else list(range(7))
        if current_day not in days:
            continue

        try:
            from datetime import time as dtime
            def _parse_t(s):
                parts = s.split(":")
                return dtime(int(parts[0]), int(parts[1]), int(parts[2]) if len(parts) > 2 else 0)
            t_start = _parse_t(sc.start_time)
            t_end   = _parse_t(sc.end_time)
        except Exception:
            continue

        in_window = False
        if t_start <= t_end:
            in_window = t_start <= current_time <= t_end
        else:
            in_window = current_time >= t_start or current_time <= t_end

        if not in_window:
            continue

        alert = ScheduleAlert(
            schedule_id=sc.schedule_id,
            camera_id=event.camera_id,
            camera_code=event.camera_code,
            ai_event_code=event.ai_event_code,
            schedule_name=sc.name,
        )
        db.add(alert)
        logger.warning(f"Schedule alert [{sc.name}]: camera {event.camera_code} at {now.strftime('%H:%M:%S')}")


def _persist_ai_event(db: Session, event: AIEventsTransactionsCreate) -> AIEventsTransactions:
    mapping = (
        db.query(AICameraMapping)
        .filter(
            AICameraMapping.camera_id == event.camera_id,
            AICameraMapping.ai_id == event.ai_id,
        )
        .first()
    )
    if not mapping:
        raise HTTPException(
            status_code=400,
            detail=f"AI service {event.ai_id} is not mapped to camera {event.camera_id}",
        )

    db_event = AIEventsTransactions(**event.dict())
    db.add(db_event)
    db.flush()
    _check_zone_alert(db_event, db)
    _check_schedule_alert(db_event, db)
    db.commit()
    db.refresh(db_event)
    logger.info(f"AI event created: {db_event.event_id}")
    return db_event


@router.post("/ai-events-transactions/", response_model=AIEventsTransactionsResponse, status_code=status.HTTP_201_CREATED)
async def create_ai_event(event: AIEventsTransactionsCreate, db: Session = Depends(get_db)):
    try:
        mapping = (
            db.query(AICameraMapping)
            .filter(
                AICameraMapping.camera_id == event.camera_id,
                AICameraMapping.ai_id == event.ai_id,
            )
            .first()
        )
        if not mapping:
            raise HTTPException(
                status_code=400,
                detail=f"AI service {event.ai_id} is not mapped to camera {event.camera_id}",
            )

        db_event = AIEventsTransactions(**event.dict())
        db.add(db_event)
        db.flush()

        _check_zone_alert(db_event, db)
        _check_schedule_alert(db_event, db)

        db.commit()
        db.refresh(db_event)
        logger.info(f"AI event created: {db_event.event_id}")
        return db_event
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error creating AI event: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/ai-events-transactions/in-out", response_model=AIEventsTransactionsResponse, status_code=status.HTTP_201_CREATED)
async def record_in_out_event(payload: InOutEventCreate, db: Session = Depends(get_db)):
    direction = payload.direction.strip().upper()
    if direction not in {"IN", "OUT"}:
        raise HTTPException(status_code=400, detail="direction must be IN or OUT")

    camera = db.query(Cameras).filter(Cameras.camera_id == payload.camera_id, Cameras.is_deleted == False).first()
    if not camera:
        raise HTTPException(status_code=404, detail="Camera not found")

    service = db.query(AIServices).filter(AIServices.ai_code == "IN_OUT_COUNT", AIServices.is_deleted == False).first()
    if not service:
        raise HTTPException(status_code=404, detail="IN_OUT_COUNT AI service not found")

    event_mapping = db.query(AIEventMapping).filter(AIEventMapping.ai_id == service.ai_id).first()
    if direction == "IN":
        event_code = event_mapping.event_code if event_mapping else "PERSON_IN"
    else:
        event_code = event_mapping.event_code_2 if event_mapping else "PERSON_OUT"

    event = AIEventsTransactionsCreate(
        ai_id=service.ai_id,
        camera_id=camera.camera_id,
        channel_no=camera.channel_no or 1,
        camera_code=camera.camera_code or str(camera.camera_id),
        ai_event_code=event_code or f"PERSON_{direction}",
        is_cloud_push=payload.is_cloud_push,
    )
    try:
        return _persist_ai_event(db, event)
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error recording {direction} event: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/ai-events-transactions/summary", response_model=AIEventsTransactionsSummary)
async def get_ai_events_summary(db: Session = Depends(get_db)):
    """
    Count IN and OUT events across all cameras.
    Uses simple ilike pattern matching on ai_event_code:
      - IN events: codes ending in 'IN'  (e.g. PERSON_IN)
      - OUT events: codes ending in 'OUT' (e.g. PERSON_OUT)
    Service-level filtering (which camera shows what) is handled at the
    occupancy layer via has_in_out / has_occupancy_service flags.
    """
    try:
        in_count = (
            db.query(func.count(AIEventsTransactions.event_id))
            .filter(AIEventsTransactions.ai_event_code.ilike("%IN"))
            .scalar() or 0
        )

        out_count = (
            db.query(func.count(AIEventsTransactions.event_id))
            .filter(AIEventsTransactions.ai_event_code.ilike("%OUT"))
            .scalar() or 0
        )

        total = in_count + out_count
        return AIEventsTransactionsSummary(in_count=in_count, out_count=out_count, total=total)
    except Exception as e:
        logger.error(f"Error fetching AI events summary: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/ai-events-transactions/", response_model=List[AIEventsTransactionsResponse])
async def get_ai_events(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    ai_id: Optional[int] = Query(None),
    camera_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
):
    try:
        query = db.query(AIEventsTransactions)
        if ai_id:
            query = query.filter(AIEventsTransactions.ai_id == ai_id)
        if camera_id:
            query = query.filter(AIEventsTransactions.camera_id == camera_id)

        events = query.order_by(AIEventsTransactions.created_time.desc()).offset(skip).limit(limit).all()
        return events
    except Exception as e:
        logger.error(f"Error fetching AI events: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/ai-events-transactions/{event_id}", response_model=AIEventsTransactionsResponse)
async def get_ai_event(event_id: int, db: Session = Depends(get_db)):
    try:
        event = db.query(AIEventsTransactions).filter(AIEventsTransactions.event_id == event_id).first()
        if not event:
            raise HTTPException(status_code=404, detail="AI event not found")
        return event
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching AI event {event_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.put("/ai-events-transactions/{event_id}", response_model=AIEventsTransactionsResponse)
async def update_ai_event(event_id: int, event: AIEventsTransactionsUpdate, db: Session = Depends(get_db)):
    try:
        db_event = db.query(AIEventsTransactions).filter(AIEventsTransactions.event_id == event_id).first()
        if not db_event:
            raise HTTPException(status_code=404, detail="AI event not found")

        update_data = event.dict(exclude_unset=True)
        for key, value in update_data.items():
            setattr(db_event, key, value)

        db.commit()
        db.refresh(db_event)
        return db_event
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error updating AI event {event_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.delete("/ai-events-transactions/{event_id}")
async def delete_ai_event(event_id: int, db: Session = Depends(get_db)):
    try:
        db_event = db.query(AIEventsTransactions).filter(AIEventsTransactions.event_id == event_id).first()
        if not db_event:
            raise HTTPException(status_code=404, detail="AI event not found")

        db.delete(db_event)
        db.commit()
        return {"message": f"AI event {event_id} deleted"}
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error deleting AI event {event_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")
