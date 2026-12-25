from pydantic import BaseModel, Field
from typing import Optional, List, Any


class CameraConfigBase(BaseModel):
    lines: Optional[List[Any]] = Field(default_factory=list, description="Normalized line coordinates")
    zones: Optional[List[Any]] = Field(default_factory=list, description="Normalized zone polygons")
    max_occupancy: Optional[int] = Field(20, description="Max occupancy threshold")
    alert_cooldown: Optional[int] = Field(30, description="Alert cooldown in seconds")
    confidence_threshold: Optional[float] = Field(0.55, description="Detection confidence threshold")
    swap_direction: Optional[bool] = Field(False, description="Swap IN/OUT direction")
    show_direction: Optional[bool] = Field(True, description="Show direction arrow")


class CameraConfigCreate(CameraConfigBase):
    pass


class CameraConfigUpdate(CameraConfigBase):
    pass


class CameraConfigResponse(CameraConfigBase):
    config_id: int
    camera_id: int

    class Config:
        from_attributes = True
