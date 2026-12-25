from pydantic import BaseModel, Field
from typing import Optional


class AICameraMappingBase(BaseModel):
    ai_id: int = Field(..., description="AI service ID")
    camera_id: int = Field(..., description="Camera ID")
    cloud_push_enabled: bool = Field(default=False, description="Cloud push enabled")
    cloud_details_id: Optional[int] = Field(None, description="Cloud integration details ID")


class AICameraMappingCreate(AICameraMappingBase):
    pass


class AICameraMappingUpdate(BaseModel):
    ai_id: Optional[int] = None
    camera_id: Optional[int] = None
    cloud_push_enabled: Optional[bool] = None
    cloud_details_id: Optional[int] = None


class AICameraMappingResponse(AICameraMappingBase):
    ai_cam_map_id: int

    class Config:
        from_attributes = True
