"""
Background Headcount Worker
============================
Periodically grabs a snapshot from every active camera that has the
OCCUPANCY_ALERT AI service assigned, runs YOLO person detection on it,
and directly updates the occupancy count + fires/resolves alerts.

This is completely INDEPENDENT of IN_OUT_COUNT:
  - IN_OUT_COUNT  → line-crossing events → PERSON_IN / PERSON_OUT DB records
  - OCCUPANCY_ALERT → live snapshot → YOLO headcount → alert if > max_occupancy

The worker writes `current_headcount` into CameraConfig.additional_info
so the occupancy endpoint can return live headcount without needing events.

Interval: HEADCOUNT_INTERVAL_SECONDS env var (default 30s). Set 0 to disable.
"""
import asyncio
import os
from datetime import datetime, timedelta, timezone
from typing import Optional
from loguru import logger

IST = timezone(timedelta(hours=5, minutes=30))

_INTERVAL    = int(os.getenv("HEADCOUNT_INTERVAL_SECONDS", "30"))
_FRAME_SKIP  = int(os.getenv("HEADCOUNT_FRAME_SKIP", "2"))  # run inference every N polls
_PERSON_CLASS_ID = 0  # COCO class 0 = person

# In-memory headcount store: camera_id → latest person count.
# Reset on server restart (worker repopulates within one interval).
_headcounts: dict = {}

# Per-camera poll counter for frame-skip: camera_id → int
_frame_counters: dict = {}


def get_headcount(camera_id: int) -> int:
    """Return the latest YOLO headcount for a camera (0 if not yet polled)."""
    return _headcounts.get(camera_id, 0)


def _ist_now() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


def _count_persons_in_image(image_bytes: bytes, confidence: float) -> int:
    """Run YOLO on image bytes and return the number of detected persons."""
    from src.services.ai_inference import ai_inference_service
    result = ai_inference_service.predict_image_bytes(
        image_bytes,
        confidence_threshold=confidence,
        class_ids=[_PERSON_CLASS_ID],
    )
    return result.get("count", 0)


def _capture_snapshot(rtsp_link: str) -> bytes:
    """Capture one frame from the RTSP stream via OpenCV."""
    import cv2
    cap = cv2.VideoCapture(rtsp_link, cv2.CAP_FFMPEG)
    try:
        if not cap.isOpened():
            raise RuntimeError(f"Cannot open stream: {rtsp_link}")
        frame = None
        # Drain up to 10 buffered frames to ensure we get the current live frame.
        for _ in range(10):
            ok, f = cap.read()
            if ok and f is not None:
                frame = f   # keep updating — no break
        if frame is None:
            raise RuntimeError("No frame received from stream")
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        if not ok:
            raise RuntimeError("Failed to encode frame")
        return buf.tobytes()
    finally:
        cap.release()


def _process_camera(cam, cfg, db) -> None:
    """
    Run headcount on one camera and handle alert logic.
    Stores current_headcount in CameraConfig.additional_info so the
    occupancy endpoint can serve live counts independently of IN/OUT events.
    """
    from src.db.models import OccupancyAlert, CameraConfig
    from src.services.ai_inference import ai_inference_service

    rtsp = getattr(cam, "rtsp_link", None)
    if not rtsp:
        logger.debug(f"Headcount: camera {cam.camera_code} has no RTSP link — skip")
        return

    if not ai_inference_service._session:
        logger.debug("Headcount: AI model not loaded yet — skip")
        return

    max_occ = getattr(cfg, "max_occupancy", 20) or 20
    confidence = getattr(cfg, "confidence_threshold", 0.2) or 0.2

    # Frame-skip: run on poll 0, 2, 4 … (i.e. first poll always runs, then every Nth)
    poll_idx = _frame_counters.get(cam.camera_id, 0)
    _frame_counters[cam.camera_id] = poll_idx + 1
    if poll_idx % _FRAME_SKIP != 0:
        logger.debug(
            f"Headcount [{cam.camera_code}]: poll {poll_idx} skipped "
            f"(frame_skip={_FRAME_SKIP})"
        )
        return

    try:
        image_bytes = _capture_snapshot(rtsp)
    except Exception as exc:
        logger.warning(f"Headcount: snapshot failed for {cam.camera_code}: {exc}")
        return

    try:
        count = _count_persons_in_image(image_bytes, confidence)
    except Exception as exc:
        logger.warning(f"Headcount: detection failed for {cam.camera_code}: {exc}")
        return

    logger.info(f"Headcount [{cam.camera_code}]: {count} person(s) in frame (max={max_occ})")

    # ── Store in memory (no DB column needed) ───────────────────────────────
    _headcounts[cam.camera_id] = count

    # ── Alert logic ──────────────────────────────────────────────────────────
    is_breached = count > max_occ

    active_alert = (
        db.query(OccupancyAlert)
        .filter(
            OccupancyAlert.camera_id == cam.camera_id,
            OccupancyAlert.resolved == False,
        )
        .order_by(OccupancyAlert.created_time.desc())
        .first()
    )

    if is_breached and not active_alert:
        alert = OccupancyAlert(
            camera_id=cam.camera_id,
            camera_code=cam.camera_code,
            occupancy=count,
            max_occupancy=max_occ,
        )
        db.add(alert)
        db.commit()
        logger.warning(
            f"🚨 Occupancy BREACH: {cam.camera_code} — "
            f"{count} people in frame, limit is {max_occ}"
        )

    elif not is_breached and active_alert:
        active_alert.resolved = True
        active_alert.resolved_time = _ist_now()
        db.commit()
        logger.info(f"✅ Occupancy RESOLVED: {cam.camera_code} — {count}/{max_occ}")


def _process_camera_safe(cam, cfg) -> None:
    """Wrapper that creates its own DB session so cameras can run in parallel."""
    from src.db.database import SessionLocal
    db = SessionLocal()
    try:
        _process_camera(cam, cfg, db)
    except Exception as exc:
        logger.error(f"Headcount [{cam.camera_code}]: unhandled error: {exc}")
        db.rollback()
    finally:
        db.close()


async def _headcount_loop() -> None:
    from src.db.database import SessionLocal
    from src.db.models import Cameras, CameraConfig
    from src.services.ai_service_mapping import camera_has_ai_service

    logger.info(f"Headcount worker started — polling every {_INTERVAL}s (OCCUPANCY_ALERT cameras only)")

    while True:
        await asyncio.sleep(_INTERVAL)
        try:
            db = SessionLocal()
            try:
                cameras = (
                    db.query(Cameras)
                    .filter(Cameras.is_active == True, Cameras.is_deleted == False)
                    .all()
                )
                cam_cfg_pairs = []
                for cam in cameras:
                    if not camera_has_ai_service(db, cam.camera_id, "OCCUPANCY_ALERT"):
                        continue
                    cfg = (
                        db.query(CameraConfig)
                        .filter(CameraConfig.camera_id == cam.camera_id)
                        .first()
                    )
                    cam_cfg_pairs.append((cam, cfg))
            finally:
                db.close()

            if cam_cfg_pairs:
                loop = asyncio.get_running_loop()
                # Each camera runs in its own thread with its own DB session
                await asyncio.gather(*[
                    loop.run_in_executor(None, _process_camera_safe, cam, cfg)
                    for cam, cfg in cam_cfg_pairs
                ])
        except asyncio.CancelledError:
            logger.info("Headcount worker cancelled — exiting loop")
            raise
        except Exception as exc:
            logger.error(f"Headcount worker error: {exc}")


def start_headcount_worker() -> Optional[asyncio.Task]:
    """Start the background loop and return the Task (caller must keep a reference)."""
    if _INTERVAL <= 0:
        logger.info("Headcount worker disabled (HEADCOUNT_INTERVAL_SECONDS=0)")
        return None
    return asyncio.create_task(_headcount_loop(), name="headcount_worker")
