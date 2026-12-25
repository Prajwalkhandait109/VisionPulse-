from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class AIEventsTransactionsBase(BaseModel):
    ai_id: int = Field(..., description="AI service ID")
    camera_id: int = Field(..., description="Camera ID")
    channel_no: int = Field(..., description="Channel number")
    camera_code: str = Field(..., description="Camera code")
    ai_event_code: str = Field(..., description="AI event code")
    is_cloud_push: bool = Field(default=False, description="Cloud push status")


class AIEventsTransactionsCreate(AIEventsTransactionsBase):
    pass


class AIEventsTransactionsUpdate(BaseModel):
    ai_id: Optional[int] = None
    camera_id: Optional[int] = None
    channel_no: Optional[int] = None
    camera_code: Optional[str] = None
    ai_event_code: Optional[str] = None
    is_cloud_push: Optional[bool] = None


class AIEventsTransactionsResponse(AIEventsTransactionsBase):
    event_id: int
    created_time: datetime

    class Config:
        from_attributes = True


class AIEventsTransactionsSummary(BaseModel):
    in_count: int
    out_count: int
    total: int


class InOutEventCreate(BaseModel):
    camera_id: int = Field(..., description="Camera ID")
    direction: str = Field(..., description="IN or OUT")
    is_cloud_push: bool = Field(default=False, description="Cloud push status")
