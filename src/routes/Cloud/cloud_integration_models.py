from pydantic import BaseModel, Field
from typing import Optional


class CloudIntegrationDetailsBase(BaseModel):
    cloud_name: str = Field(..., description="Cloud service name")
    protocol: str = Field(..., description="Protocol (MQTT, HTTPS, WebSocket)")
    server_url: str = Field(..., description="Server URL")
    base_path: str = Field(..., description="Base path")
    port: int = Field(..., description="Port number")


class CloudIntegrationDetailsCreate(CloudIntegrationDetailsBase):
    pass


class CloudIntegrationDetailsUpdate(BaseModel):
    cloud_name: Optional[str] = None
    protocol: Optional[str] = None
    server_url: Optional[str] = None
    base_path: Optional[str] = None
    port: Optional[int] = None


class CloudIntegrationDetailsResponse(CloudIntegrationDetailsBase):
    cloud_details_id: int

    class Config:
        from_attributes = True
