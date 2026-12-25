"""
Background Line-Crossing Worker
================================
Automatically detects people crossing configured virtual lines on RTSP cameras
and writes PERSON_IN / PERSON_OUT events to the ai_events_transactions table.

This makes IN_OUT_COUNT fully autonomous — no external SDK or NVR push needed.

Design:
  - Polls every LINECROSS_INTERVAL_SECONDS seconds (default: 2s)
  - Only runs for cameras with IN_OUT_COUNT AI service assigned
  - Reads line config from CameraConfig.lines (normalized 0-1 coordinates)
  - Uses YOLO person detection + simple centroid tracker
  - Detects crossing via cross-product sign change between frames
  - Respects swap_direction flag and per-camera cooldown

Line format expected in CameraConfig.lines (from UI):
  [
    {"x1": 0.1, "y1": 0.5, "x2": 0.9, "y2": 0.5},   # normalized 0-1
    ...
  ]
  OR pixel coords (auto-detected if values > 1):
  [
    {"x1": 100, "y1": 300, "x2": 800, "y2": 300},
  ]
"""
import asyncio
import os
import time
from datetime import datetime, timedelta, timezone
from loguru import logger
from typing import Dict, List, Optional, Tuple

IST = timezone(timedelta(hours=5, minutes=30))

_INTERVAL   = float(os.getenv("LINECROSS_INTERVAL_SECONDS", "2"))
_MAX_DIST   = int(os.getenv("LINECROSS_MAX_TRACK_DIST", "150"))  # px — max centroid jump between frames
_FRAME_SKIP = int(os.getenv("LINECROSS_FRAME_SKIP", "2"))        # run inference every N polls
_PERSON_CLS = 0   # COCO class 0 = person

# ── per-camera state ─────────────────────────────────────────────────────────
# camera_id → {"prev_centroids": [...], "last_event_time": float, "frame_counter": int}
_state: Dict[int, dict] = {}


# ─────────────────────────────────────────────────────────────────────────────
# Geometry helpers
# ─────────────────────────────────────────────────────────────────────────────

def _cross(ox, oy, ax, ay, bx, by) -> float:
    """Z-component of cross product (OA × OB)."""
    return (ax - ox) * (by - oy) - (ay - oy) * (bx - ox)


def _sign(v: float) -> int:
    if v > 0:
        return 1
    if v < 0:
        return -1
    return 0


def _parse_line(line) -> Optional[Tuple[float, float, float, float]]:
    """
    Parse a line definition into (x1, y1, x2, y2).
    Handles formats stored by the UI:

    Format A - list of {x,y} point dicts (ACTUAL UI FORMAT):
      [{'x': 0.4093, 'y': 0.2969}, {'x': 0.6231, 'y': 0.3008}]

    Format B - flat dict with x1/y1/x2/y2:
      {'x1': 0.1, 'y1': 0.5, 'x2': 0.9, 'y2': 0.5}

    Format C - list of [x, y] pairs:
      [[0.1, 0.5], [0.9, 0.5]]

    Format D - flat list:
      [0.1, 0.5, 0.9, 0.5]

    Returns None if the line cannot be parsed.
    """
    try:
        # Format A: list of point dicts [{'x':..,'y':..}, {'x':..,'y':..}]
        if isinstance(line, (list, tuple)) and len(line) >= 2:
            if isinstance(line[0], dict) and "x" in line[0] and "y" in line[0]:
                p1, p2 = line[0], line[1]
                return (
                    float(p1["x"]), float(p1["y"]),
                    float(p2["x"]), float(p2["y"]),
                )

        # Format B: flat dict with x1/y1/x2/y2 or startX/startY/endX/endY
        if isinstance(line, dict):
            if "x1" in line:
                return (
                    float(line["x1"]), float(line["y1"]),
                    float(line["x2"]), float(line["y2"]),
                )
            if "startX" in line:
                return (
                    float(line["startX"]), float(line["startY"]),
                    float(line["endX"]),  float(line["endY"]),
                )

        # Format C: list of [x, y] pairs
        if isinstance(line, (list, tuple)) and len(line) >= 2:
            if isinstance(line[0], (list, tuple)) and len(line[0]) >= 2:
                return (
                    float(line[0][0]), float(line[0][1]),
                    float(line[1][0]), float(line[1][1]),
                )

        # Format D: flat list of 4 numbers [x1, y1, x2, y2]
        if isinstance(line, (list, tuple)) and len(line) >= 4:
            flat = [float(v) for v in line]
            return flat[0], flat[1], flat[2], flat[3]

    except (TypeError, ValueError, KeyError, IndexError):
        pass
    return None


def _detect_crossings(
    prev_centroids: List[Tuple[float, float]],
    curr_centroids: List[Tuple[float, float]],
    lines: List[dict],
    img_w: int,
    img_h: int,
    swap_direction: bool,
    max_dist: int,
) -> List[str]:
    """
    For each curr centroid, find its nearest prev centroid within max_dist.
    Check if the movement vector crosses any configured line.
    Returns list of "IN" or "OUT" strings for each detected crossing.
    """
    # Scale tracking distance to image size so fast walkers are still tracked.
    # Allow up to 45% of the longest image dimension regardless of max_dist setting.
    if img_w > 0 and img_h > 0:
        effective_max = max(max_dist, int(max(img_w, img_h) * 0.45))
    else:
        effective_max = max_dist

    events = []
    for cx, cy in curr_centroids:
        # find nearest previous centroid
        best = None
        best_d = effective_max * effective_max
        for px, py in prev_centroids:
            d = (cx - px) ** 2 + (cy - py) ** 2
            if d < best_d:
                best_d = d
                best = (px, py)

        if best is None:
            continue  # new person, no history

        px, py = best
        for line in lines:
            coords = _parse_line(line)
            if coords is None:
                continue
            x1, y1, x2, y2 = coords

            # convert normalized (0-1) → pixel if needed
            if x1 <= 1.0 and x2 <= 1.0 and y1 <= 1.0 and y2 <= 1.0:
                x1 *= img_w; y1 *= img_h
                x2 *= img_w; y2 *= img_h

            # sign of cross product before and after
            sign_prev = _sign(_cross(x1, y1, x2, y2, px, py))
            sign_curr = _sign(_cross(x1, y1, x2, y2, cx, cy))

            if sign_prev == 0 or sign_curr == 0 or sign_prev == sign_curr:
                continue  # no crossing

            # Positive → one side, Negative → other side
            direction = "IN" if sign_curr > 0 else "OUT"
            if swap_direction:
                direction = "OUT" if direction == "IN" else "IN"
            events.append(direction)

    return events


# ─────────────────────────────────────────────────────────────────────────────
# Detection helper
# ─────────────────────────────────────────────────────────────────────────────

def _detect_persons(image_bytes: bytes, confidence: float) -> Tuple[List[Tuple[float, float]], int, int]:
    """Run YOLO and return (centroids, img_w, img_h)."""
    from src.services.ai_inference import ai_inference_service
    import cv2, numpy as np

    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return [], 0, 0
    h, w = img.shape[:2]

    result = ai_inference_service.predict_image_bytes(
        image_bytes, confidence_threshold=confidence, class_ids=[_PERSON_CLS]
    )
    centroids = []
    for det in result.get("detections", []):
        bbox = det.get("bbox", [])
        if len(bbox) >= 4:
            x1, y1, x2, y2 = bbox[:4]
            centroids.append(((x1 + x2) / 2, (y1 + y2) / 2))
    return centroids, w, h


def _capture_frame(rtsp_link: str) -> bytes:
    """Grab a current JPEG frame from the RTSP stream, draining the buffer first."""
    import cv2
    cap = cv2.VideoCapture(rtsp_link, cv2.CAP_FFMPEG)
    try:
        if not cap.isOpened():
            raise RuntimeError(f"Cannot open: {rtsp_link}")
        frame = None
        # Read up to 10 frames without breaking so we drain any buffered/stale
        # frames and get the most recent one from the live stream.
        for _ in range(10):
            ok, f = cap.read()
            if ok and f is not None:
                frame = f   # keep updating — no break
        if frame is None:
            raise RuntimeError("No frame received")
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        if not ok:
            raise RuntimeError("Encode failed")
        return buf.tobytes()
    finally:
        cap.release()


# ─────────────────────────────────────────────────────────────────────────────
# DB write
# ─────────────────────────────────────────────────────────────────────────────

def _write_event(cam, direction: str, db) -> None:
    """Write a PERSON_IN or PERSON_OUT event to ai_events_transactions."""
    from src.db.models import AIEventsTransactions, AIServices, AICameraMapping, AIEventMapping

    service = (
        db.query(AIServices)
        .filter(AIServices.ai_code == "IN_OUT_COUNT", AIServices.is_deleted == False)
        .first()
    )
    if not service:
        logger.warning("LineCross: IN_OUT_COUNT service not found in DB")
        return

    mapping = (
        db.query(AICameraMapping)
        .filter(
            AICameraMapping.camera_id == cam.camera_id,
            AICameraMapping.ai_id == service.ai_id,
        )
        .first()
    )
    if not mapping:
        logger.debug(f"LineCross: camera {cam.camera_code} has no IN_OUT_COUNT mapping — skip")
        return

    event_map = db.query(AIEventMapping).filter(AIEventMapping.ai_id == service.ai_id).first()
    if direction == "IN":
        event_code = (event_map.event_code if event_map else None) or "PERSON_IN"
    else:
        event_code = (event_map.event_code_2 if event_map else None) or "PERSON_OUT"

    db_event = AIEventsTransactions(
        ai_id=service.ai_id,
        camera_id=cam.camera_id,
        channel_no=getattr(cam, "channel_no", 1) or 1,
        camera_code=cam.camera_code or str(cam.camera_id),
        ai_event_code=event_code,
        is_cloud_push=False,
    )
    db.add(db_event)
    db.commit()
    logger.info(f"LineCross [{cam.camera_code}]: {direction} → {event_code}")


# ─────────────────────────────────────────────────────────────────────────────
# Per-camera processing
# ─────────────────────────────────────────────────────────────────────────────

def _process_camera(cam, cfg, db) -> None:
    from src.services.ai_inference import ai_inference_service

    cam_code = cam.camera_code or str(cam.camera_id)
    rtsp = getattr(cam, "rtsp_link", None)
    if not rtsp:
        logger.debug(f"LineCross [{cam_code}]: no RTSP link — skip")
        return
    if not ai_inference_service._session:
        logger.warning(f"LineCross [{cam_code}]: AI model not loaded — skip")
        return

    lines = getattr(cfg, "lines", None) or []
    if not lines:
        logger.info(f"LineCross [{cam_code}]: no lines configured — skip (configure a line in camera settings)")
        return

    # Log raw line data once to help diagnose format issues
    logger.debug(f"LineCross [{cam_code}]: raw lines = {lines}")

    # Pre-validate lines
    parsed_lines = [_parse_line(l) for l in lines]
    valid_lines  = [c for c in parsed_lines if c is not None]
    if not valid_lines:
        logger.warning(f"LineCross [{cam_code}]: {len(lines)} line(s) in config but none could be parsed — raw={lines}")
        return
    logger.debug(f"LineCross [{cam_code}]: {len(valid_lines)} valid line(s) parsed")

    confidence   = float(getattr(cfg, "confidence_threshold", 0.2) or 0.2)
    swap_dir     = bool(getattr(cfg, "swap_direction", False))
    cooldown_sec = int(getattr(cfg, "alert_cooldown", 5) or 5)

    cam_id = cam.camera_id
    state  = _state.setdefault(cam_id, {"prev_centroids": [], "last_event_time": 0.0, "frame_counter": 0})

    # Frame-skip: run on poll 0, 2, 4 … (first poll always runs, then every Nth)
    poll_idx = state["frame_counter"]
    state["frame_counter"] = poll_idx + 1
    if poll_idx % _FRAME_SKIP != 0:
        logger.debug(
            f"LineCross [{cam_code}]: poll {poll_idx} skipped "
            f"(frame_skip={_FRAME_SKIP})"
        )
        return

    try:
        image_bytes = _capture_frame(rtsp)
    except Exception as exc:
        logger.warning(f"LineCross [{cam_code}]: snapshot failed: {exc}")
        _state[cam_id]["prev_centroids"] = []
        return

    try:
        curr_centroids, img_w, img_h = _detect_persons(image_bytes, confidence)
    except Exception as exc:
        logger.warning(f"LineCross [{cam_code}]: detection failed: {exc}")
        _state[cam_id]["prev_centroids"] = []
        return

    logger.info(
        f"LineCross [{cam_code}]: {len(curr_centroids)} person(s) detected "
        f"({img_w}x{img_h}), prev={len(state['prev_centroids'])}, "
        f"conf={confidence}, swap={swap_dir}"
    )

    prev_centroids = state["prev_centroids"]
    crossings = _detect_crossings(
        prev_centroids, curr_centroids, lines,
        img_w, img_h, swap_dir, _MAX_DIST
    )

    if crossings:
        logger.info(f"LineCross [{cam_code}]: crossings detected = {crossings}")
    else:
        logger.debug(f"LineCross [{cam_code}]: no crossings this frame")

    now = time.monotonic()
    for direction in crossings:
        if now - state["last_event_time"] < cooldown_sec:
            logger.info(f"LineCross [{cam_code}]: {direction} suppressed (cooldown {cooldown_sec}s)")
            continue
        try:
            _write_event(cam, direction, db)
            state["last_event_time"] = now
        except Exception as exc:
            logger.warning(f"LineCross [{cam_code}]: failed to write event: {exc}")
            db.rollback()

    _state[cam_id]["prev_centroids"] = curr_centroids


# ─────────────────────────────────────────────────────────────────────────────
# Main loop
# ─────────────────────────────────────────────────────────────────────────────

def _process_camera_safe(cam, cfg) -> None:
    """Wrapper that creates its own DB session so cameras can run in parallel."""
    from src.db.database import SessionLocal
    db = SessionLocal()
    try:
        _process_camera(cam, cfg, db)
    except Exception as exc:
        logger.error(f"LineCross [{cam.camera_code}]: unhandled error: {exc}")
        db.rollback()
    finally:
        db.close()


async def _linecross_loop() -> None:
    from src.db.database import SessionLocal
    from src.db.models import Cameras, CameraConfig
    from src.services.ai_service_mapping import camera_has_ai_service

    logger.info(
        f"Line-crossing worker started — polling every {_INTERVAL}s "
        f"(IN_OUT_COUNT cameras only)"
    )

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
                logger.debug(f"LineCross: scanning {len(cameras)} active camera(s)")
                in_out_cams = []
                for cam in cameras:
                    if camera_has_ai_service(db, cam.camera_id, "IN_OUT_COUNT"):
                        in_out_cams.append(cam)

                if not in_out_cams:
                    logger.debug("LineCross: no cameras have IN_OUT_COUNT service assigned")
                else:
                    logger.debug(f"LineCross: {len(in_out_cams)} camera(s) have IN_OUT_COUNT — running in parallel")

                # Load configs while we still have the shared DB session
                cam_cfg_pairs = []
                for cam in in_out_cams:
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
            logger.info("Line-crossing worker cancelled — exiting loop")
            raise
        except Exception as exc:
            logger.error(f"Line-crossing worker error: {exc}")


def start_linecross_worker() -> Optional[asyncio.Task]:
    """Start the background loop and return the Task (caller must keep a reference)."""
    if _INTERVAL <= 0:
        logger.info("Line-crossing worker disabled (LINECROSS_INTERVAL_SECONDS=0)")
        return None
    return asyncio.create_task(_linecross_loop(), name="linecross_worker")
