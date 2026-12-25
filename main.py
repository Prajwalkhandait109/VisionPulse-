"""
AI Gateway — FastAPI Entry Point
MySQL + SQLAlchemy + JWT Auth
"""
import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from loguru import logger

load_dotenv()

from src.db.database import Base, engine, SessionLocal
from src.db.models import AIEventMapping, AIServices, User
from src.routes.all_routes import router

# Create all tables
Base.metadata.create_all(bind=engine)


def _seed_admin():
    """Create admin user on first startup if env vars are set."""
    admin_username = os.getenv("ADMIN_USERNAME")
    admin_password = os.getenv("ADMIN_PASSWORD")
    if not admin_username or not admin_password:
        return
    try:
        from src.routes.Auth.auth_utils import get_password_hash

        db = SessionLocal()
        try:
            existing = db.query(User).filter(User.username == admin_username).first()
            if not existing:
                admin = User(
                    username=admin_username,
                    hashed_password=get_password_hash(admin_password),
                    is_active=True,
                )
                db.add(admin)
                db.commit()
                logger.info(f"Admin user '{admin_username}' created")
            else:
                logger.info(f"Admin user '{admin_username}' already exists — skipping")
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception as e:
        logger.warning(f"Could not seed admin user: {e}")


def _seed_default_ai_services():
    """Create built-in AI services needed by the dashboard."""
    default_services = [
        {
            "ai_code": "IN_OUT_COUNT",
            "ai_name": "In / Out Count",
            "ai_description": "Counts people crossing configured lines and emits IN/OUT events.",
            "event_code": "PERSON_IN",
            "event_code_2": "PERSON_OUT",
            "additional_info": {
                "category": "occupancy",
                "event_codes": ["PERSON_IN", "PERSON_OUT"],
                "model_path": os.getenv("AI_MODEL_PATH", "./models/yolov8n-person.onnx"),
            },
        },
        {
            "ai_code": "OCCUPANCY_ALERT",
            "ai_name": "Occupancy Alert",
            "ai_description": "Raises alerts when camera occupancy crosses the configured maximum threshold.",
            "event_code": "OCCUPANCY_ALERT",
            "event_code_2": "OCCUPANCY_RESOLVED",
            "additional_info": {
                "category": "alert",
                "event_codes": ["OCCUPANCY_ALERT", "OCCUPANCY_RESOLVED"],
                "depends_on": "IN_OUT_COUNT",
            },
        },
    ]

    db = SessionLocal()
    try:
        for item in default_services:
            service = db.query(AIServices).filter(AIServices.ai_code == item["ai_code"]).first()
            if not service:
                service = AIServices(
                    ai_code=item["ai_code"],
                    ai_name=item["ai_name"],
                    ai_description=item["ai_description"],
                    additional_info=item["additional_info"],
                )
                db.add(service)
                db.flush()
                logger.info(f"Default AI service '{item['ai_code']}' created")
            else:
                changed = False
                if service.is_deleted:
                    service.is_deleted = False
                    changed = True
                for field in ("ai_name", "ai_description"):
                    if not getattr(service, field):
                        setattr(service, field, item[field])
                        changed = True
                if not service.additional_info:
                    service.additional_info = item["additional_info"]
                    changed = True
                if changed:
                    logger.info(f"Default AI service '{item['ai_code']}' restored")

            mapping = (
                db.query(AIEventMapping)
                .filter(
                    AIEventMapping.ai_id == service.ai_id,
                    AIEventMapping.event_code == item["event_code"],
                    AIEventMapping.event_code_2 == item["event_code_2"],
                )
                .first()
            )
            if not mapping:
                db.add(
                    AIEventMapping(
                        ai_id=service.ai_id,
                        event_code=item["event_code"],
                        event_code_2=item["event_code_2"],
                    )
                )
                logger.info(f"Default event mapping for '{item['ai_code']}' created")

        db.commit()
    except Exception as e:
        db.rollback()
        logger.warning(f"Could not seed default AI services: {e}")
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    _seed_admin()
    _seed_default_ai_services()

    # ── Eager AI model load ───────────────────────────────────────
    try:
        from src.services.ai_inference import ai_inference_service
        logger.info(f"Loading AI model: {ai_inference_service.model_path}")
        ai_inference_service.load()
        # Warm-up: run one blank inference so JIT/ONNX graphs are compiled
        import numpy as np
        import cv2
        blank = np.zeros((256, 256, 3), dtype=np.uint8)
        ok, buf = cv2.imencode(".jpg", blank)
        if ok:
            ai_inference_service.predict_image_bytes(buf.tobytes())
        logger.info(
            f"AI model loaded and warmed up — "
            f"input_size={ai_inference_service._input_size}, "
            f"confidence={ai_inference_service.confidence_threshold}"
        )
    except FileNotFoundError as exc:
        logger.warning(f"AI model file not found — inference disabled: {exc}")
    except RuntimeError as exc:
        logger.warning(f"AI model load failed (missing onnxruntime/opencv?): {exc}")
    except Exception as exc:
        logger.warning(f"AI model load failed: {exc}")
    # ─────────────────────────────────────────────────────────────

    # ── Start headcount background worker ────────────────────────
    background_tasks = []
    try:
        from src.services.headcount_worker import start_headcount_worker
        task = start_headcount_worker()
        if task is not None:
            background_tasks.append(task)
    except Exception as exc:
        logger.warning(f"Headcount worker failed to start: {exc}")
    # ─────────────────────────────────────────────────────────────

    # ── Start line-crossing IN/OUT worker ─────────────────────────
    try:
        from src.services.line_crossing_worker import start_linecross_worker
        task = start_linecross_worker()
        if task is not None:
            background_tasks.append(task)
    except Exception as exc:
        logger.warning(f"Line-crossing worker failed to start: {exc}")
    # ─────────────────────────────────────────────────────────────

    # Keep references on app state so the GC cannot collect the Tasks
    app.state.background_tasks = background_tasks

    logger.info("AI Gateway API started")
    yield
    logger.info("AI Gateway API shutting down")

    # ── Cancel background tasks gracefully ───────────────────────
    for task in background_tasks:
        task.cancel()
    for task in background_tasks:
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            logger.warning(f"Background task {task.get_name()} raised on shutdown: {exc}")
    logger.info("Background workers stopped")



app = FastAPI(
    title="AI Gateway API",
    version="2.0.0",
    description="AI Camera Gateway — MySQL backend with JWT auth",
    lifespan=lifespan,
)

# CORS — configurable via env. Default: same-origin only (no cross-origin).
# Set CORS_ORIGINS to a comma-separated list of trusted origins, or "*" to allow all.
_cors_env = os.getenv("CORS_ORIGINS", "").strip()
if _cors_env == "*":
    _cors_origins = ["*"]
    _allow_credentials = False  # spec: cannot combine "*" with credentials
elif _cors_env:
    _cors_origins = [o.strip() for o in _cors_env.split(",") if o.strip()]
    _allow_credentials = True
else:
    _cors_origins = []  # same-origin only
    _allow_credentials = False

if _cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials=_allow_credentials,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(router)


# ─── Static files ────────────────────────────────────────────────
_STATIC_DIR = Path(__file__).parent / "static"
if _STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

# Serve the UI at root
_UI_FILE = _STATIC_DIR / "index.html"


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def serve_ui():
    if _UI_FILE.exists():
        response = HTMLResponse(content=_UI_FILE.read_text(encoding="utf-8"))
    else:
        response = HTMLResponse(content="<h1>AI Gateway API</h1><p>Visit <a href='/docs'>/docs</a></p>")

    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


@app.get("/ping")
async def ping():
    return {"message": "AI Gateway API is running", "version": "2.0.0"}


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return Response(status_code=204)


@app.get("/.well-known/appspecific/com.chrome.devtools.json", include_in_schema=False)
async def chrome_devtools_metadata():
    return Response(status_code=204)
