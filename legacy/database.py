"""
AI Gateway — Database Module
SQLite3 + SQLAlchemy ORM
Adapted from user's PostgreSQL schema for local RPi4 deployment.
"""
from sqlalchemy import (
    create_engine, Column, Integer, String, Boolean, DateTime, JSON,
    ForeignKey, Index, event
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship, sessionmaker, Session
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import json

# ── Timezone ───────────────────────────────────────────────
IST = ZoneInfo('Asia/Kolkata')

def ist_now() -> datetime:
    """Return naive datetime in IST (SQLite doesn't store tz info well)."""
    return datetime.now(IST).replace(tzinfo=None)

# ── Engine ───────────────────────────────────────────────────
DB_PATH = Path("/app/data/ai_gateway.db")
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(
    f"sqlite:///{DB_PATH}",
    connect_args={"check_same_thread": False},
    echo=False,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# ── JSON type adapter for SQLite ───────────────────────────
# SQLite stores JSON as TEXT; we ensure dicts are serialized
@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_conn, connection_record):
    dbapi_conn.execute("PRAGMA foreign_keys=ON")

# ── Models ─────────────────────────────────────────────────
class PanelInfo(Base):
    __tablename__ = "panel_info"

    panel_id       = Column(Integer, primary_key=True, index=True)
    panel_number   = Column(String, unique=True, index=True)
    panel_name     = Column(String)
    created_time   = Column(DateTime(timezone=False), default=ist_now)
    updated_time   = Column(DateTime(timezone=False), default=ist_now, onupdate=ist_now)
    is_deleted     = Column(Boolean, default=False)
    mac_address    = Column(String)
    hardware_info  = Column(JSON, default={})


class AIModel(Base):
    """Track uploaded AI model files."""
    __tablename__ = "ai_models"

    model_id       = Column(Integer, primary_key=True, index=True)
    model_name     = Column(String, nullable=False)
    model_path     = Column(String, nullable=False)   # Path to .onnx/.tflite file
    model_type     = Column(String, default="onnx")   # onnx | tflite | pt
    input_size     = Column(Integer, default=640)       # e.g. 640x640
    class_names    = Column(JSON, default=["person"])   # Classes this model detects
    is_active      = Column(Boolean, default=False)
    created_time   = Column(DateTime(timezone=False), default=ist_now)
    version        = Column(String, default="1.0.0")
    metadata       = Column(JSON, default={})           # mAP, params, GFLOPs, etc.


class AIServices(Base):
    __tablename__ = "ai_services"

    ai_id          = Column(Integer, primary_key=True, index=True)
    ai_code        = Column(String, unique=True, index=True)
    ai_name        = Column(String)
    ai_description = Column(String)
    is_deleted     = Column(Boolean, default=False)
    created_time   = Column(DateTime(timezone=False), default=ist_now)
    updated_time   = Column(DateTime(timezone=False), default=ist_now, onupdate=ist_now)
    additional_info = Column(JSON, default={})

    event_mappings  = relationship("AIEventMapping", back_populates="ai_service")
    camera_mappings = relationship("AICameraMapping", back_populates="ai_service")
    events          = relationship("AIEventsTransactions", back_populates="ai_service")


class AIEventMapping(Base):
    __tablename__ = "ai_event_mapping"

    ai_event_map_id = Column(Integer, primary_key=True, index=True)
    ai_id           = Column(Integer, ForeignKey("ai_services.ai_id"))
    event_code      = Column(String)

    ai_service = relationship("AIServices", back_populates="event_mappings")


class CameraConfig(Base):
    """Drawing config: lines, zones, thresholds per camera."""
    __tablename__ = "camera_configs"

    config_id       = Column(Integer, primary_key=True, index=True)
    camera_id       = Column(Integer, ForeignKey("cameras.camera_id"), unique=True)
    lines           = Column(JSON, default=[])    # [[{x,y},{x,y}], ...] normalized 0-1
    zones           = Column(JSON, default=[])    # [[{x,y},...], ...] normalized 0-1
    max_occupancy   = Column(Integer, default=20)
    alert_cooldown  = Column(Integer, default=30) # seconds
    confidence_threshold = Column(JSON, default=0.55)
    swap_direction  = Column(Boolean, default=False)
    show_direction  = Column(Boolean, default=True)
    updated_time    = Column(DateTime(timezone=False), default=ist_now, onupdate=ist_now)

    camera = relationship("Cameras", back_populates="config")


class Cameras(Base):
    __tablename__ = "cameras"

    camera_id      = Column(Integer, primary_key=True, index=True)
    camera_name    = Column(String)
    ip_address     = Column(String)
    rtsp_link      = Column(String)
    channel_no     = Column(Integer)
    camera_port    = Column(Integer)
    http_port      = Column(Integer)
    is_deleted     = Column(Boolean, default=False)
    is_active      = Column(Boolean, default=True)
    created_time   = Column(DateTime(timezone=False), default=ist_now)
    updated_time   = Column(DateTime(timezone=False), default=ist_now, onupdate=ist_now)
    camera_code    = Column(String, unique=True, index=True)
    model_id       = Column(Integer, ForeignKey("ai_models.model_id"), nullable=True)
    # Drawing overlay in DB (normalized coords)
    lines_overlay  = Column(JSON, default=[])
    zones_overlay  = Column(JSON, default=[])

    camera_mappings = relationship("AICameraMapping", back_populates="camera")
    events          = relationship("AIEventsTransactions", back_populates="camera")
    config          = relationship("CameraConfig", back_populates="camera", uselist=False)


class AICameraMapping(Base):
    __tablename__ = "ai_camera_mapping"

    ai_cam_map_id       = Column(Integer, primary_key=True, index=True)
    ai_id               = Column(Integer, ForeignKey("ai_services.ai_id"))
    camera_id           = Column(Integer, ForeignKey("cameras.camera_id"))
    cloud_push_enabled  = Column(Boolean, default=False)
    cloud_details_id    = Column(Integer, ForeignKey("cloud_integration_details.cloud_details_id"))

    ai_service      = relationship("AIServices", back_populates="camera_mappings")
    camera          = relationship("Cameras", back_populates="camera_mappings")
    cloud_details   = relationship("CloudIntegrationDetails", back_populates="camera_mappings")


class CloudIntegrationDetails(Base):
    __tablename__ = "cloud_integration_details"

    cloud_details_id = Column(Integer, primary_key=True, index=True)
    cloud_name       = Column(String)
    protocol         = Column(String)
    server_url       = Column(String)
    base_path        = Column(String)
    port             = Column(Integer)
    auth_token       = Column(String, nullable=True)
    is_active        = Column(Boolean, default=True)

    camera_mappings = relationship("AICameraMapping", back_populates="cloud_details")


class AIEventsTransactions(Base):
    __tablename__ = "ai_events_transactions"

    event_id       = Column(Integer, primary_key=True, index=True)
    ai_id          = Column(Integer, ForeignKey("ai_services.ai_id"))
    camera_id      = Column(Integer, ForeignKey("cameras.camera_id"))
    channel_no     = Column(Integer)
    camera_code    = Column(String)
    ai_event_code  = Column(String)
    created_time   = Column(DateTime(timezone=False), default=ist_now)
    is_cloud_push  = Column(Boolean, default=False)
    event_data     = Column(JSON, default={})   # bbox, track_id, direction, zone_id, etc.

    ai_service = relationship("AIServices", back_populates="events")
    camera     = relationship("Cameras", back_populates="events")


class InferenceStats(Base):
    """Per-camera inference performance stats."""
    __tablename__ = "inference_stats"

    stat_id        = Column(Integer, primary_key=True, index=True)
    camera_id      = Column(Integer, ForeignKey("cameras.camera_id"))
    timestamp      = Column(DateTime(timezone=False), default=ist_now)
    fps            = Column(JSON, default=0.0)
    latency_ms     = Column(JSON, default=0.0)
    detections     = Column(Integer, default=0)
    tracks         = Column(Integer, default=0)
    cpu_percent    = Column(JSON, default=0.0)
    memory_mb      = Column(JSON, default=0.0)


# ── Create all tables ──────────────────────────────────────
def init_db():
    Base.metadata.create_all(bind=engine)
    # Seed default AI services
    db = SessionLocal()
    try:
        if db.query(AIServices).count() == 0:
            services = [
                AIServices(ai_code="SVC_LINE_CROSS",  ai_name="Line Crossing",     ai_description="Detect when objects cross a defined line"),
                AIServices(ai_code="SVC_OCCUPANCY",  ai_name="Occupancy Alert",     ai_description="Monitor zones for occupancy threshold"),
                AIServices(ai_code="SVC_IN_OUT",     ai_name="In/Out Counting",     ai_description="Count objects crossing IN and OUT"),
                AIServices(ai_code="SVC_HEAD_COUNT", ai_name="Head Count",          ai_description="Real-time person count in frame or zone"),
            ]
            db.add_all(services)
            db.commit()
    finally:
        db.close()


def get_db():
    """FastAPI dependency for DB sessions."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
