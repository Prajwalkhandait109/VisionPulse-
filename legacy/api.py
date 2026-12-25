"""
AI Gateway — FastAPI Backend
All CRUD endpoints + streaming + inference + config API.
"""
import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2
import numpy as np
import redis.asyncio as aioredis
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session

from database import (
    AIModel, AIServices, AICameraMapping, AIEventsTransactions,
    Cameras, CameraConfig, CloudIntegrationDetails, get_db, init_db,
    PanelInfo, SessionLocal,
)
from camera_stream import CameraStream, StreamConfig, StreamManager
from ai_inference import Pipeline, SORTTracker, YOLOONNX
from logic_engine import LineConfig, LogicEngine, OccupancyDetector, ZoneConfig

# ── Setup ──────────────────────────────────────────
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

MODELS_DIR = Path("/app/models")
MODELS_DIR.mkdir(exist_ok=True)

# Global state
stream_manager = StreamManager()
pipelines: Dict[str, Pipeline] = {}
logic_engine = LogicEngine()
redis_client: Optional[aioredis.Redis] = None

# ── Redis ─────────────────────────────────────────
async def get_redis() -> aioredis.Redis:
    global redis_client
    if redis_client is None:
        redis_client = aioredis.from_url(
            os.getenv("REDIS_URL", "redis://localhost:6379"),
            decode_responses=True,
        )
    return redis_client


# ── Lifespan ──────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    logger.info("Database initialized")
    global redis_client
    try:
        redis_client = await get_redis()
        await redis_client.ping()
        logger.info("Redis connected")
    except Exception as e:
        logger.warning(f"Redis not available: {e}")
    
    # Start background inference worker
    asyncio.create_task(inference_worker())
    logger.info("Inference worker started")
    
    yield
    stream_manager.stop_all()
    if redis_client:
        await redis_client.close()
    logger.info("Shutdown complete")


app = FastAPI(
    title="AI Gateway API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ═══════════════════════════════════════════════════
# CAMERAS
# ═══════════════════════════════════════════════════

@app.get("/api/cameras", response_model=List[Dict])
def list_cameras(db: Session = Depends(get_db)):
    """List all cameras with their AI service assignments."""
    cameras = db.query(Cameras).filter(Cameras.is_deleted == False).all()
    result = []
    for cam in cameras:
        svc_ids = [m.ai_id for m in cam.camera_mappings]
        svc_names = []
        for mid in svc_ids:
            svc = db.query(AIServices).filter(AIServices.ai_id == mid).first()
            if svc:
                svc_names.append(svc.ai_code)
        result.append({
            "camera_id": cam.camera_id,
            "camera_name": cam.camera_name,
            "camera_code": cam.camera_code,
            "ip_address": cam.ip_address,
            "rtsp_link": cam.rtsp_link,
            "channel_no": cam.channel_no,
            "camera_port": cam.camera_port,
            "http_port": cam.http_port,
            "is_active": cam.is_active,
            "created_time": cam.created_time.isoformat() if cam.created_time else None,
            "model_id": cam.model_id,
            "services": svc_names,
        })
    return result


@app.post("/api/cameras")
def add_camera(data: Dict, db: Session = Depends(get_db)):
    """Add a new camera and start its stream."""
    cam = Cameras(
        camera_name=data.get("camera_name"),
        camera_code=data.get("camera_code"),
        ip_address=data.get("ip_address"),
        rtsp_link=data.get("rtsp_link"),
        channel_no=data.get("channel_no", 1),
        camera_port=data.get("camera_port", 554),
        http_port=data.get("http_port", 80),
        is_active=True,
    )
    db.add(cam)
    db.commit()
    db.refresh(cam)

    # Start stream
    if cam.rtsp_link and cam.is_active:
        stream_manager.add_camera(
            camera_code=cam.camera_code,
            rtsp_url=cam.rtsp_link,
            resolution=(640, 360),
        )

    # Create empty config
    config = CameraConfig(camera_id=cam.camera_id)
    db.add(config)
    db.commit()

    return {"camera_id": cam.camera_id, "camera_code": cam.camera_code}


@app.put("/api/cameras/{camera_id}")
def update_camera(camera_id: int, data: Dict, db: Session = Depends(get_db)):
    cam = db.query(Cameras).filter(Cameras.camera_id == camera_id).first()
    if not cam:
        raise HTTPException(404, "Camera not found")
    for key, val in data.items():
        if hasattr(cam, key):
            setattr(cam, key, val)
    db.commit()
    return {"ok": True}


@app.delete("/api/cameras/{camera_id}")
def delete_camera(camera_id: int, db: Session = Depends(get_db)):
    cam = db.query(Cameras).filter(Cameras.camera_id == camera_id).first()
    if not cam:
        raise HTTPException(404, "Camera not found")
    cam.is_deleted = True
    db.commit()
    stream_manager.remove_camera(cam.camera_code)
    return {"ok": True}


# ═══════════════════════════════════════════════════
# VIDEO STREAMING (MJPEG)
# ═══════════════════════════════════════════════════

async def mjpeg_generator(camera_code: str):
    """Yield MJPEG frames from camera stream."""
    boundary = b"--frame"
    stream = stream_manager.get_stream(camera_code)
    if stream is None:
        # Try to start it
        db = SessionLocal()
        try:
            cam = db.query(Cameras).filter(
                Cameras.camera_code == camera_code,
                Cameras.is_deleted == False
            ).first()
            if cam and cam.rtsp_link:
                stream = stream_manager.add_camera(
                    camera_code=camera_code,
                    rtsp_url=cam.rtsp_link,
                )
        finally:
            db.close()

    while True:
        jpeg = stream.get_jpeg(quality=80) if stream else None
        if jpeg:
            yield boundary + b"\r\n" + b"Content-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
        else:
            # Yield placeholder when offline
            placeholder = _offline_jpeg(camera_code)
            yield boundary + b"\r\n" + b"Content-Type: image/jpeg\r\n\r\n" + placeholder + b"\r\n"
        await asyncio.sleep(1 / 15)  # cap at 15fps for RPi4


def _offline_jpeg(camera_code: str) -> bytes:
    """Generate an offline placeholder image."""
    img = np.zeros((360, 640, 3), dtype=np.uint8)
    cv2.putText(img, f"{camera_code} — Offline", (50, 180),
                cv2.FONT_HERSHEY_SIMPLEX, 1.0, (80, 80, 80), 2)
    _, buf = cv2.imencode('.jpg', img)
    return buf.tobytes()


@app.get("/stream/{camera_code}")
async def video_feed(camera_code: str):
    """MJPEG streaming endpoint."""
    return StreamingResponse(
        mjpeg_generator(camera_code),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={
            "Cache-Control": "no-cache, no-store",
            "Pragma": "no-cache",
            "Expires": "0",
        }
    )


@app.get("/snapshot/{camera_code}")
async def snapshot(camera_code: str):
    """Single JPEG snapshot for config canvas background."""
    stream = stream_manager.get_stream(camera_code)
    jpeg = stream.get_snapshot(quality=95) if stream else None
    if not jpeg:
        jpeg = _offline_jpeg(camera_code)
    return StreamingResponse(iter([jpeg]), media_type="image/jpeg")


# ═══════════════════════════════════════════════════
# CAMERA CONFIG (LINES + ZONES)
# ═══════════════════════════════════════════════════

@app.get("/api/camera-config/{camera_code}")
def get_camera_config(camera_code: str, db: Session = Depends(get_db)):
    """Get line/zone config for a camera."""
    cam = db.query(Cameras).filter(Cameras.camera_code == camera_code).first()
    if not cam:
        raise HTTPException(404, "Camera not found")

    config = db.query(CameraConfig).filter(CameraConfig.camera_id == cam.camera_id).first()
    if not config:
        config = CameraConfig(camera_id=cam.camera_id)
        db.add(config)
        db.commit()

    return {
        "camera_id": cam.camera_id,
        "camera_code": cam.camera_code,
        "lines": config.lines or [],
        "zones": config.zones or [],
        "max_occupancy": config.max_occupancy,
        "alert_cooldown": config.alert_cooldown,
        "confidence_threshold": config.confidence_threshold,
        "swap_direction": config.swap_direction,
        "show_direction": config.show_direction,
    }


@app.post("/api/camera-config/{camera_code}")
def save_camera_config(camera_code: str, data: Dict, db: Session = Depends(get_db)):
    """Save line/zone config for a camera."""
    cam = db.query(Cameras).filter(Cameras.camera_code == camera_code).first()
    if not cam:
        raise HTTPException(404, "Camera not found")

    config = db.query(CameraConfig).filter(CameraConfig.camera_id == cam.camera_id).first()
    if not config:
        config = CameraConfig(camera_id=cam.camera_id)
        db.add(config)

    config.lines = data.get("lines", [])
    config.zones = data.get("zones", [])
    config.max_occupancy = data.get("max_occupancy", 20)
    config.alert_cooldown = data.get("alert_cooldown", 30)
    config.confidence_threshold = data.get("confidence_threshold", 0.55)
    config.swap_direction = data.get("swap_direction", False)
    config.show_direction = data.get("show_direction", True)

    # Also save to camera for convenience
    cam.lines_overlay = config.lines
    cam.zones_overlay = config.zones

    db.commit()

    # Publish config change to Redis
    asyncio.create_task(_publish_config_update(camera_code, config))

    return {"ok": True, "camera_code": camera_code}


async def _publish_config_update(camera_code: str, config: CameraConfig):
    try:
        r = await get_redis()
        await r.publish(
            f"config:{camera_code}",
            json.dumps({
                "lines": config.lines,
                "zones": config.zones,
                "max_occupancy": config.max_occupancy,
            })
        )
    except Exception as e:
        logger.warning(f"Redis publish failed: {e}")


# ═══════════════════════════════════════════════════
# AI MODELS
# ═══════════════════════════════════════════════════

@app.post("/api/models/upload")
async def upload_model(
    file: UploadFile = File(...),
    model_name: str = Form(...),
    model_type: str = Form("onnx"),
    input_size: int = Form(640),
    class_names: str = Form("person"),
    version: str = Form("1.0.0"),
    db: Session = Depends(get_db),
):
    """Upload an ONNX/TFLite model file."""
    ext = Path(file.filename).suffix.lower()
    safe_name = f"{model_name.replace(' ', '_')}_{int(time.time())}{ext}"
    save_path = MODELS_DIR / safe_name

    with open(save_path, "wb") as f:
        content = await file.read()
        f.write(content)

    model = AIModel(
        model_name=model_name,
        model_path=str(save_path),
        model_type=model_type,
        input_size=input_size,
        class_names=[c.strip() for c in class_names.split(",")],
        version=version,
        is_active=False,
    )
    db.add(model)
    db.commit()
    db.refresh(model)

    return {
        "model_id": model.model_id,
        "model_name": model.model_name,
        "model_path": model.model_path,
        "model_type": model.model_type,
        "size_bytes": len(content),
    }


@app.get("/api/models")
def list_models(db: Session = Depends(get_db)):
    """List all uploaded models."""
    models = db.query(AIModel).all()
    return [
        {
            "model_id": m.model_id,
            "model_name": m.model_name,
            "model_type": m.model_type,
            "input_size": m.input_size,
            "class_names": m.class_names,
            "is_active": m.is_active,
            "version": m.version,
            "created_time": m.created_time.isoformat() if m.created_time else None,
            "model_path": m.model_path,
        }
        for m in models
    ]


@app.post("/api/models/{model_id}/activate")
def activate_model(model_id: int, camera_code: Optional[str] = None, db: Session = Depends(get_db)):
    """Activate a model (optionally assign to a specific camera)."""
    model = db.query(AIModel).filter(AIModel.model_id == model_id).first()
    if not model:
        raise HTTPException(404, "Model not found")

    # Deactivate others if requested (global activation)
    if camera_code is None:
        db.query(AIModel).update({"is_active": False})

    model.is_active = True
    db.commit()

    # If camera-specific, assign
    if camera_code:
        cam = db.query(Cameras).filter(Cameras.camera_code == camera_code).first()
        if cam:
            cam.model_id = model_id
            db.commit()

    return {"ok": True, "model_id": model_id, "is_active": True}


@app.delete("/api/models/{model_id}")
def delete_model(model_id: int, db: Session = Depends(get_db)):
    """Delete a model file and record."""
    model = db.query(AIModel).filter(AIModel.model_id == model_id).first()
    if not model:
        raise HTTPException(404, "Model not found")

    try:
        Path(model.model_path).unlink(missing_ok=True)
    except Exception:
        pass

    db.delete(model)
    db.commit()
    return {"ok": True}


# ═══════════════════════════════════════════════════
# AI SERVICES
# ═══════════════════════════════════════════════════

@app.get("/api/ai-services")
def list_ai_services(db: Session = Depends(get_db)):
    services = db.query(AIServices).filter(AIServices.is_deleted == False).all()
    return [
        {
            "ai_id": s.ai_id,
            "ai_code": s.ai_code,
            "ai_name": s.ai_name,
            "ai_description": s.ai_description,
            "additional_info": s.additional_info,
        }
        for s in services
    ]


@app.get("/api/ai-services/{ai_id}/camera-mappings")
def get_service_camera_mappings(ai_id: int, db: Session = Depends(get_db)):
    mappings = db.query(AICameraMapping).filter(AICameraMapping.ai_id == ai_id).all()
    return [
        {
            "ai_cam_map_id": m.ai_cam_map_id,
            "camera_id": m.camera_id,
            "cloud_push_enabled": m.cloud_push_enabled,
        }
        for m in mappings
    ]


@app.post("/api/ai-camera-mapping")
def assign_service_to_camera(data: Dict, db: Session = Depends(get_db)):
    """Enable/disable an AI service for a camera."""
    mapping = db.query(AICameraMapping).filter(
        AICameraMapping.ai_id == data["ai_id"],
        AICameraMapping.camera_id == data["camera_id"],
    ).first()

    if mapping:
        mapping.cloud_push_enabled = data.get("cloud_push_enabled", mapping.cloud_push_enabled)
    else:
        mapping = AICameraMapping(
            ai_id=data["ai_id"],
            camera_id=data["camera_id"],
            cloud_push_enabled=data.get("cloud_push_enabled", False),
        )
        db.add(mapping)

    db.commit()
    db.refresh(mapping)
    return {"ai_cam_map_id": mapping.ai_cam_map_id}


# ═══════════════════════════════════════════════════
# EVENTS
# ═══════════════════════════════════════════════════

@app.get("/api/events")
def list_events(
    camera_code: Optional[str] = None,
    event_type: Optional[str] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    """Get events with optional filters."""
    q = db.query(AIEventsTransactions)
    if camera_code:
        q = q.filter(AIEventsTransactions.camera_code == camera_code)
    if event_type:
        q = q.filter(AIEventsTransactions.ai_event_code == event_type)

    events = q.order_by(AIEventsTransactions.created_time.desc()).limit(limit).all()
    return [
        {
            "event_id": e.event_id,
            "camera_code": e.camera_code,
            "ai_event_code": e.ai_event_code,
            "event_data": e.event_data,
            "created_time": e.created_time.isoformat() if e.created_time else None,
            "is_cloud_push": e.is_cloud_push,
        }
        for e in events
    ]


@app.get("/api/events/sse/{camera_code}")
async def events_sse(camera_code: str):
    """Server-Sent Events for live event updates."""
    async def event_stream():
        last_check = time.time()
        db = SessionLocal()
        try:
            while True:
                # Poll for new events (simple approach — in production use Redis pub/sub)
                events = db.query(AIEventsTransactions).filter(
                    AIEventsTransactions.camera_code == camera_code,
                    AIEventsTransactions.created_time > datetime.fromtimestamp(last_check)
                ).order_by(AIEventsTransactions.created_time.desc()).all()

                if events:
                    for e in reversed(events):  # oldest first
                        data = json.dumps({
                            "event_id": e.event_id,
                            "camera_code": e.camera_code,
                            "event_type": e.ai_event_code,
                            "event_data": e.event_data,
                            "timestamp": e.created_time.isoformat() if e.created_time else None,
                        })
                        yield f"data: {data}\n\n"
                    last_check = time.time()

                await asyncio.sleep(1.0)
        finally:
            db.close()

    from datetime import datetime
    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ═══════════════════════════════════════════════════
# PANEL INFO
# ═══════════════════════════════════════════════════

@app.get("/api/panel-info")
def get_panel_info(db: Session = Depends(get_db)):
    panel = db.query(PanelInfo).first()
    if not panel:
        return {}
    return {
        "panel_id": panel.panel_id,
        "panel_number": panel.panel_number,
        "panel_name": panel.panel_name,
        "mac_address": panel.mac_address,
        "hardware_info": panel.hardware_info,
        "created_time": panel.created_time.isoformat() if panel.created_time else None,
    }


@app.put("/api/panel-info")
def update_panel_info(data: Dict, db: Session = Depends(get_db)):
    panel = db.query(PanelInfo).first()
    if not panel:
        panel = PanelInfo()
        db.add(panel)

    for key, val in data.items():
        if hasattr(panel, key):
            setattr(panel, key, val)
    db.commit()
    return {"ok": True}


# ═══════════════════════════════════════════════════
# CLOUD INTEGRATION
# ═══════════════════════════════════════════════════

@app.get("/api/cloud-config")
def get_cloud_config(db: Session = Depends(get_db)):
    cloud = db.query(CloudIntegrationDetails).first()
    if not cloud:
        return {}
    return {
        "cloud_details_id": cloud.cloud_details_id,
        "cloud_name": cloud.cloud_name,
        "protocol": cloud.protocol,
        "server_url": cloud.server_url,
        "base_path": cloud.base_path,
        "port": cloud.port,
        "is_active": cloud.is_active,
    }


@app.put("/api/cloud-config")
def update_cloud_config(data: Dict, db: Session = Depends(get_db)):
    cloud = db.query(CloudIntegrationDetails).first()
    if not cloud:
        cloud = CloudIntegrationDetails()
        db.add(cloud)

    for key, val in data.items():
        if hasattr(cloud, key):
            setattr(cloud, key, val)
    db.commit()
    return {"ok": True}


# ═══════════════════════════════════════════════════
# SYSTEM STATS (RPi4)
# ═══════════════════════════════════════════════════

@app.get("/api/system/stats")
def system_stats():
    """Get RPi4 system stats."""
    import subprocess

    stats = {
        "cpu_percent": 0,
        "memory_percent": 0,
        "temperature": 0,
        "disk_percent": 0,
        "uptime": "0d 0h",
    }

    try:
        # CPU
        out = subprocess.check_output(["cat", "/proc/loadavg"], text=True)
        load = float(out.split()[0])
        stats["cpu_percent"] = round(min(load * 100 / 4, 100), 1)  # 4 cores
    except Exception:
        pass

    try:
        # Memory
        out = subprocess.check_output(["free", "-m"], text=True)
        lines = out.strip().split("\n")
        mem_line = lines[1].split()
        total, used = int(mem_line[1]), int(mem_line[2])
        stats["memory_percent"] = round(used / total * 100, 1)
        stats["memory_used_mb"] = used
        stats["memory_total_mb"] = total
    except Exception:
        pass

    try:
        # Temperature
        out = subprocess.check_output(["vcgencmd", "measure_temp"], text=True)
        stats["temperature"] = float(out.replace("temp=", "").replace("'C\n", ""))
    except Exception:
        pass

    try:
        # Disk
        out = subprocess.check_output(["df", "-h", "/"], text=True)
        line = out.strip().split("\n")[1]
        parts = line.split()
        stats["disk_percent"] = int(parts[4].replace("%", ""))
    except Exception:
        pass

    try:
        # Uptime
        out = subprocess.check_output(["cat", "/proc/uptime"], text=True)
        seconds = float(out.split()[0])
        days = int(seconds // 86400)
        hours = int((seconds % 86400) // 3600)
        stats["uptime"] = f"{days}d {hours}h"
    except Exception:
        pass

    return stats


# ═══════════════════════════════════════════════════
# STATIC FILES (UI)
# ═══════════════════════════════════════════════════

from fastapi.responses import FileResponse, HTMLResponse

# Serve the UI HTML file
@app.get("/", response_class=HTMLResponse)
def serve_ui():
    ui_path = Path(__file__).parent / "gateway-ui.html"
    if ui_path.exists():
        return FileResponse(str(ui_path))
    return HTMLResponse("""
    <!DOCTYPE html>
    <html><head><meta charset="UTF-8"><title>AI Gateway</title>
    <style>body{background:#06080f;color:#c9d1d9;font-family:sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;}</style>
    </head><body><div style="text-align:center;">
    <h1>🧠 AI Gateway</h1><p>Backend is running. Upload gateway-ui.html to serve the UI.</p>
    <p>API Docs: <a href="/docs">/docs</a> | OpenAPI: <a href="/openapi.json">/openapi.json</a></p>
    </div></body></html>
    """)

@app.get("/ui")
def serve_ui_alt():
    return serve_ui()

# Also serve other static files if they exist
@app.get("/{filename:path}")
def serve_static(filename: str):
    allowed = {"gateway-ui.html", "index.html", "style.css", "app.js"}
    if filename not in allowed:
        raise HTTPException(404)
    fpath = Path(__file__).parent / filename
    if fpath.exists():
        return FileResponse(str(fpath))
    raise HTTPException(404)


# ═══════════════════════════════════════════════════
# BACKGROUND WORKER: INFERENCE LOOP
# ═══════════════════════════════════════════════════

async def inference_worker():
    """
    Background task: for each active camera with a model assigned,
    grab frames, run detection + tracking, and emit events.
    """
    db = SessionLocal()
    try:
        active_model = db.query(AIModel).filter(AIModel.is_active == True).first()
        if not active_model:
            logger.info("No active model — inference worker idle")
            return

        detector = YOLOONNX(active_model.model_path, input_size=active_model.input_size)
        tracker = SORTTracker(max_age=30, min_hits=2, iou_threshold=0.3)
        pipeline = Pipeline(detector, tracker, frame_skip=2)

        while True:
            for code, stream in list(stream_manager.all_streams().items()):
                frame = stream.latest_frame
                if frame is None:
                    continue

                cam = db.query(Cameras).filter(Cameras.camera_code == code).first()
                if not cam or not cam.is_active:
                    continue

                # Run inference
                tracks, latency, eff_fps = pipeline.process(frame)

                # Build logic configs from DB
                config = db.query(CameraConfig).filter(CameraConfig.camera_id == cam.camera_id).first()
                lines = []
                zones = []
                if config:
                    for l in (config.lines or []):
                        if len(l) == 2:
                            lines.append(LineConfig(
                                name="line",
                                x1=l[0]["x"], y1=l[0]["y"],
                                x2=l[1]["x"], y2=l[1]["y"],
                                swap_direction=config.swap_direction,
                            ))
                    for z in (config.zones or []):
                        zones.append(ZoneConfig(
                            name="zone",
                            points=[(p["x"], p["y"]) for p in z],
                            max_occupancy=config.max_occupancy,
                            alert_cooldown=config.alert_cooldown,
                        ))

                # Logic engine
                h, w = frame.shape[:2]
                events = logic_engine.process(code, tracks, lines, zones, w, h)

                # Store events to DB + Redis
                for evt in events:
                    tx = AIEventsTransactions(
                        ai_id=1,  # placeholder
                        camera_id=cam.camera_id,
                        channel_no=cam.channel_no,
                        camera_code=code,
                        ai_event_code=evt["event_type"],
                        event_data=evt,
                        is_cloud_push=False,
                    )
                    db.add(tx)

                # Publish metadata to Redis
                metadata = pipeline.get_metadata(tracks, code)
                try:
                    r = await get_redis()
                    for m in metadata:
                        await r.xadd(f"stream:{code}:detections", m, maxlen=100)
                except Exception as e:
                    logger.debug(f"Redis publish failed: {e}")

                db.commit()

            await asyncio.sleep(0.067)  # ~15 fps target

    except Exception as e:
        logger.error(f"Inference worker error: {e}", exc_info=True)
    finally:
        db.close()


# ═══════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")
