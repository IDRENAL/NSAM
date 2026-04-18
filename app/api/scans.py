from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Request, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.config import settings
from app.models import Network, ScanJob, ScanJobStatus
from app.rate_limit import limiter
from app.schemas.scan import ScanJobOut
from app.tasks.scan_tasks import ACTIVE_SCAN_STATUSES, scan_network_task

router = APIRouter(prefix="/scans", tags=["scans"])


@router.post(
    "/{network_id}",
    response_model=ScanJobOut,
    status_code=status.HTTP_202_ACCEPTED,
)
@limiter.limit(settings.rate_limit_scans)
async def start_scan(
    request: Request,
    network_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    db: DbSession,
) -> ScanJob:
    network = await db.scalar(
        select(Network).where(
            Network.id == network_id,
            Network.user_id == user.id,
        ),
    )
    if network is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Network not found",
        )

    active_job = await db.scalar(
        select(ScanJob).where(
            ScanJob.network_id == network_id,
            ScanJob.status.in_(ACTIVE_SCAN_STATUSES),
        ),
    )
    if active_job is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Scan already in progress (scan_job_id={active_job.id})",
        )

    scan_job = ScanJob(network_id=network_id, status=ScanJobStatus.PENDING)
    db.add(scan_job)
    await db.commit()
    await db.refresh(scan_job)

    scan_network_task.delay(scan_job.id)
    return scan_job
