from datetime import datetime

from pydantic import BaseModel

from app.schemas.change_event import ChangeEventOut
from app.schemas.network import NetworkOut


class HostSummary(BaseModel):
    total: int
    by_status: dict[str, int]


class LastScanJob(BaseModel):
    id: int
    status: str
    started_at: datetime | None
    finished_at: datetime | None
    hosts_found: int
    error_message: str | None


class DashboardOut(BaseModel):
    network: NetworkOut
    hosts: HostSummary
    last_scan_job: LastScanJob | None
    recent_changes: list[ChangeEventOut]
