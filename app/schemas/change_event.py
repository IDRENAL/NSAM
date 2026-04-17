from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.change_event import ChangeEventType


class ChangeEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    network_id: int
    host_id: int
    event_type: ChangeEventType
    old_value: str | None
    new_value: str | None
    detected_at: datetime


class ChangeEventPage(BaseModel):
    items: list[ChangeEventOut]
    total: int
    limit: int
    offset: int
