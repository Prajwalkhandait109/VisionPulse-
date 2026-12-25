from pydantic import BaseModel, Field
from typing import Optional


class AIEventMappingBase(BaseModel):
    ai_id: int = Field(..., description="AI service ID")
    event_code: str = Field(..., description="IN event code")
    event_code_2: Optional[str] = Field(None, description="OUT event code")


class AIEventMappingCreate(AIEventMappingBase):
    pass


class AIEventMappingUpdate(BaseModel):
    ai_id: Optional[int] = None
    event_code: Optional[str] = None
    event_code_2: Optional[str] = None


class AIEventMappingResponse(AIEventMappingBase):
    ai_event_map_id: int

    class Config:
        from_attributes = True
