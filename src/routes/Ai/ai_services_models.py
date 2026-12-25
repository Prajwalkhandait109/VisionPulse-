from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
from datetime import datetime


class AIServicesBase(BaseModel):
    ai_code: str = Field(..., description="AI service code")
    ai_name: str = Field(..., description="AI service name")
    ai_description: Optional[str] = Field(None, description="AI service description")
    additional_info: Optional[Dict[str, Any]] = Field(default_factory=dict)


class AIServicesCreate(AIServicesBase):
    pass


class AIServicesUpdate(BaseModel):
    ai_code: Optional[str] = None
    ai_name: Optional[str] = None
    ai_description: Optional[str] = None
    additional_info: Optional[Dict[str, Any]] = None
    is_deleted: Optional[bool] = None


class AIServicesResponse(AIServicesBase):
    ai_id: int
    is_deleted: bool
    created_time: datetime
    updated_time: datetime

    class Config:
        from_attributes = True
