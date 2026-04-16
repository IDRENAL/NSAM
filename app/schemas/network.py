from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, IPvAnyNetwork


class NetworkCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    subnet: IPvAnyNetwork
    scan_interval_min: int = Field(default=15, ge=1, le=1440)
    is_active: bool = True


class NetworkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    name: str
    subnet: IPvAnyNetwork
    scan_interval_min: int
    is_active: bool
    last_scanned_at: datetime | None
    created_at: datetime
    updated_at: datetime
