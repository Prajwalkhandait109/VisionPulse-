from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
from datetime import datetime


class PanelInfoBase(BaseModel):
    panel_number: str = Field(..., description="Panel number")
    panel_name: str = Field(..., description="Panel name")
    mac_address: Optional[str] = Field(None, description="MAC address")
    hardware_info: Optional[Dict[str, Any]] = Field(default_factory=dict)


class PanelInfoCreate(PanelInfoBase):
    pass


class PanelInfoUpdate(BaseModel):
    panel_number: Optional[str] = None
    panel_name: Optional[str] = None
    mac_address: Optional[str] = None
    hardware_info: Optional[Dict[str, Any]] = None
    is_deleted: Optional[bool] = None


class PanelInfoResponse(PanelInfoBase):
    panel_id: int
    is_deleted: bool
    created_time: datetime
    updated_time: datetime

    class Config:
        from_attributes = True
