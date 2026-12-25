from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class CamerasBase(BaseModel):
    camera_name: Optional[str] = Field(None, description="Camera name")
    ip_address: Optional[str] = Field(None, description="IP address")
    rtsp_link: str = Field(..., description="RTSP link")
    channel_no: int = Field(..., description="Channel number")
    camera_port: Optional[int] = Field(None, description="Camera port")
    http_port: Optional[int] = Field(None, description="HTTP port")
    camera_code: str = Field(..., description="Camera code")


class CamerasCreate(CamerasBase):
    pass


class CamerasUpdate(BaseModel):
    camera_name: Optional[str] = None
    ip_address: Optional[str] = None
    rtsp_link: Optional[str] = None
    channel_no: Optional[int] = None
    camera_port: Optional[int] = None
    http_port: Optional[int] = None
    camera_code: Optional[str] = None
    is_deleted: Optional[bool] = None
    is_active: Optional[bool] = None


class CamerasResponse(CamerasBase):
    camera_id: int
    is_active: bool
    is_deleted: bool
    created_time: datetime
    updated_time: datetime

    class Config:
        from_attributes = True
