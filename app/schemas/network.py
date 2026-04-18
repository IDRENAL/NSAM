from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, IPvAnyNetwork

from app.models import ChangeEventType


class NetworkCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    subnet: IPvAnyNetwork
    scan_interval_min: int = Field(default=15, ge=1, le=1440)
    is_active: bool = True
    notify_on_types: list[ChangeEventType] = Field(
        default_factory=lambda: list(ChangeEventType)
    )
    alert_email_enabled: bool = True
    alert_telegram_enabled: bool = False


class NetworkUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    scan_interval_min: int | None = Field(default=None, ge=1, le=1440)
    is_active: bool | None = None
    notify_on_types: list[ChangeEventType] | None = None
    alert_email_enabled: bool | None = None
    alert_telegram_enabled: bool | None = None


class NetworkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    name: str
    subnet: IPvAnyNetwork
    scan_interval_min: int
    is_active: bool
    last_scanned_at: datetime | None
    notify_on_types: list[str]
    alert_email_enabled: bool
    alert_telegram_enabled: bool
    created_at: datetime
    updated_at: datetime
