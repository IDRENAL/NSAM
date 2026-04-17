from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.scan_job import ScanJobStatus


class ScanJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    network_id: int
    status: ScanJobStatus
    started_at: datetime | None
    finished_at: datetime | None
    hosts_found: int
    error_message: str | None
    created_at: datetime
    updated_at: datetime
