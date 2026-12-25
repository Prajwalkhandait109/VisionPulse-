from sqlalchemy import Column, Integer, String, Boolean, DateTime, JSON, ForeignKey, Text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from datetime import datetime, timezone, timedelta

Base = declarative_base()

IST = timezone(timedelta(hours=5, minutes=30))


def ist_now():
    return datetime.now(IST).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    user_id = Column(Integer, primary_key=True, index=True)
    username = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True)
    created_time = Column(DateTime, default=ist_now)
    updated_time = Column(DateTime, default=ist_now, onupdate=ist_now)


class PanelInfo(Base):
    __tablename__ = "panel_info"

    panel_id = Column(Integer, primary_key=True, index=True)
    panel_number = Column(String(255), unique=True, index=True)
    panel_name = Column(String(255))
    created_time = Column(DateTime, default=ist_now)
    updated_time = Column(DateTime, default=ist_now, onupdate=ist_now)
    is_deleted = Column(Boolean, default=False)
    mac_address = Column(String(255))
    hardware_info = Column(JSON, default=dict)


class AIServices(Base):
    __tablename__ = "ai_services"

    ai_id = Column(Integer, primary_key=True, index=True)
    ai_code = Column(String(255), unique=True, index=True)
    ai_name = Column(String(255))
    ai_description = Column(Text)
    is_deleted = Column(Boolean, default=False)
    created_time = Column(DateTime, default=ist_now)
    updated_time = Column(DateTime, default=ist_now, onupdate=ist_now)
    additional_info = Column(JSON, default=dict)

    event_mappings = relationship("AIEventMapping", back_populates="ai_service")
    camera_mappings = relationship("AICameraMapping", back_populates="ai_service")
    events = relationship("AIEventsTransactions", back_populates="ai_service")


class AIEventMapping(Base):
    __tablename__ = "ai_event_mapping"

    ai_event_map_id = Column(Integer, primary_key=True, index=True)
    ai_id = Column(Integer, ForeignKey("ai_services.ai_id"))
    event_code = Column(String(255))
    event_code_2 = Column(String(255), nullable=True)

    ai_service = relationship("AIServices", back_populates="event_mappings")


class Cameras(Base):
    __tablename__ = "cameras"

    camera_id = Column(Integer, primary_key=True, index=True)
    camera_name = Column(String(255))
    ip_address = Column(String(255))
    rtsp_link = Column(Text)
    channel_no = Column(Integer)
    camera_port = Column(Integer)
    http_port = Column(Integer)
    is_deleted = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    created_time = Column(DateTime, default=ist_now)
    updated_time = Column(DateTime, default=ist_now, onupdate=ist_now)
    camera_code = Column(String(255), unique=True, index=True)

    camera_mappings = relationship("AICameraMapping", back_populates="camera")
    events = relationship("AIEventsTransactions", back_populates="camera")
    config = relationship("CameraConfig", back_populates="camera", uselist=False)


class CameraConfig(Base):
    """Stores line and zone drawing configurations per camera."""
    __tablename__ = "camera_configs"

    config_id = Column(Integer, primary_key=True, index=True)
    camera_id = Column(Integer, ForeignKey("cameras.camera_id"), unique=True)
    lines = Column(JSON, default=list)
    zones = Column(JSON, default=list)
    max_occupancy = Column(Integer, default=20)
    alert_cooldown = Column(Integer, default=30)
    confidence_threshold = Column(JSON, default=0.55)
    swap_direction = Column(Boolean, default=False)
    show_direction = Column(Boolean, default=True)
    updated_time = Column(DateTime, default=ist_now, onupdate=ist_now)

    camera = relationship("Cameras", back_populates="config")



class AICameraMapping(Base):
    __tablename__ = "ai_camera_mapping"

    ai_cam_map_id = Column(Integer, primary_key=True, index=True)
    ai_id = Column(Integer, ForeignKey("ai_services.ai_id"))
    camera_id = Column(Integer, ForeignKey("cameras.camera_id"))
    cloud_push_enabled = Column(Boolean, default=False)
    cloud_details_id = Column(Integer, ForeignKey("cloud_integration_details.cloud_details_id"), nullable=True)

    ai_service = relationship("AIServices", back_populates="camera_mappings")
    camera = relationship("Cameras", back_populates="camera_mappings")
    cloud_details = relationship("CloudIntegrationDetails", back_populates="camera_mappings")


class CloudIntegrationDetails(Base):
    __tablename__ = "cloud_integration_details"

    cloud_details_id = Column(Integer, primary_key=True, index=True)
    cloud_name = Column(String(255))
    protocol = Column(String(50))
    server_url = Column(Text)
    base_path = Column(String(255))
    port = Column(Integer)

    camera_mappings = relationship("AICameraMapping", back_populates="cloud_details")


class AIEventsTransactions(Base):
    __tablename__ = "ai_events_transactions"

    event_id = Column(Integer, primary_key=True, index=True)
    ai_id = Column(Integer, ForeignKey("ai_services.ai_id"))
    camera_id = Column(Integer, ForeignKey("cameras.camera_id"))
    channel_no = Column(Integer)
    camera_code = Column(String(255))
    ai_event_code = Column(String(255))
    created_time = Column(DateTime, default=ist_now)
    is_cloud_push = Column(Boolean, default=False)

    ai_service = relationship("AIServices", back_populates="events")
    camera = relationship("Cameras", back_populates="events")


class OccupancyAlert(Base):
    __tablename__ = "occupancy_alerts"

    alert_id = Column(Integer, primary_key=True, index=True)
    camera_id = Column(Integer, ForeignKey("cameras.camera_id"), nullable=False)
    camera_code = Column(String(255))
    occupancy = Column(Integer, nullable=False)
    max_occupancy = Column(Integer, nullable=False)
    resolved = Column(Boolean, default=False)
    created_time = Column(DateTime, default=ist_now)
    resolved_time = Column(DateTime, nullable=True)

    camera = relationship("Cameras")


class ZoneAlert(Base):
    """Alert triggered when a person enters a restricted zone."""
    __tablename__ = "zone_alerts"

    alert_id = Column(Integer, primary_key=True, index=True)
    camera_id = Column(Integer, ForeignKey("cameras.camera_id"), nullable=False)
    camera_code = Column(String(255))
    zone_name = Column(String(255))           # e.g. "Zone 2"
    ai_event_code = Column(String(255))       # original event code
    resolved = Column(Boolean, default=False)
    created_time = Column(DateTime, default=ist_now)
    resolved_time = Column(DateTime, nullable=True)

    camera = relationship("Cameras")


class ScheduleConfig(Base):
    """Defines a restricted time window. Any event within this window triggers ScheduleAlert."""
    __tablename__ = "schedule_configs"

    schedule_id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)            # e.g. "Night Restriction"
    start_time = Column(String(8), nullable=False)        # "21:00:00"
    end_time = Column(String(8), nullable=False)          # "07:00:00"
    days = Column(JSON, default=list)                     # [0,1,2,3,4,5,6] (Mon=0)
    camera_ids = Column(JSON, default=list)               # [] = all cameras
    enabled = Column(Boolean, default=True)
    created_time = Column(DateTime, default=ist_now)
    updated_time = Column(DateTime, default=ist_now, onupdate=ist_now)

    alerts = relationship("ScheduleAlert", back_populates="schedule")


class ScheduleAlert(Base):
    """Alert triggered when activity is detected during a restricted schedule window."""
    __tablename__ = "schedule_alerts"

    alert_id = Column(Integer, primary_key=True, index=True)
    schedule_id = Column(Integer, ForeignKey("schedule_configs.schedule_id"), nullable=True)
    camera_id = Column(Integer, ForeignKey("cameras.camera_id"), nullable=False)
    camera_code = Column(String(255))
    ai_event_code = Column(String(255))
    schedule_name = Column(String(255))
    resolved = Column(Boolean, default=False)
    created_time = Column(DateTime, default=ist_now)
    resolved_time = Column(DateTime, nullable=True)

    schedule = relationship("ScheduleConfig", back_populates="alerts")
    camera = relationship("Cameras")
