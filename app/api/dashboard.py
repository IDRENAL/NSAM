from __future__ import annotations

from typing import Annotated, Final

from fastapi import APIRouter, HTTPException, Path, status
from sqlalchemy import func, select

from app.api.deps import CurrentUser, DbSession
from app.models import ChangeEvent, Host, Network, ScanJob, ScanJobStatus
from app.redis_client import redis_client
from app.schemas.change_event import ChangeEventOut
from app.schemas.dashboard import DashboardOut, HostSummary, LastScanJob
from app.schemas.network import NetworkOut
from app.utils.logger import logger

router = APIRouter(tags=["dashboard"])

DASHBOARD_CACHE_KEY: Final[str] = "dashboard:{network_id}"
DASHBOARD_CACHE_TTL_SEC: Final[int] = 60

RECENT_CHANGES_LIMIT: Final[int] = 10


@router.get(
    "/networks/{network_id}/dashboard",
    response_model=DashboardOut,
)
async def get_network_dashboard(
    network_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    db: DbSession,
) -> DashboardOut:
    network = await db.scalar(
        select(Network).where(
            Network.id == network_id,
            Network.user_id == user.id,
        )
    )
    if network is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Network not found",
        )

    cache_key = DASHBOARD_CACHE_KEY.format(network_id=network_id)
    cached = await _read_cache(cache_key)
    if cached is not None:
        return cached

    dashboard = await _build_dashboard(db, network)
    await _write_cache(cache_key, dashboard)
    return dashboard


async def _read_cache(key: str) -> DashboardOut | None:
    try:
        payload = await redis_client.get(key)
    except Exception as exc:
        logger.warning("dashboard cache read failed: {}", exc)
        return None
    if payload is None:
        return None
    try:
        return DashboardOut.model_validate_json(payload)
    except ValueError as exc:
        logger.warning("dashboard cache decode failed for key {}: {}", key, exc)
        return None


async def _write_cache(key: str, dashboard: DashboardOut) -> None:
    try:
        await redis_client.set(
            key, dashboard.model_dump_json(), ex=DASHBOARD_CACHE_TTL_SEC
        )
    except Exception as exc:
        logger.warning("dashboard cache write failed: {}", exc)


async def _build_dashboard(db, network: Network) -> DashboardOut:
    total = await db.scalar(
        select(func.count()).select_from(Host).where(Host.network_id == network.id)
    )
    by_status_rows = (
        await db.execute(
            select(Host.status, func.count())
            .where(Host.network_id == network.id)
            .group_by(Host.status)
        )
    ).all()
    by_status = {str(status.value): int(cnt) for status, cnt in by_status_rows}

    last_job = await db.scalar(
        select(ScanJob)
        .where(
            ScanJob.network_id == network.id,
            ScanJob.status.in_([ScanJobStatus.DONE, ScanJobStatus.FAILED]),
        )
        .order_by(ScanJob.finished_at.desc().nullslast(), ScanJob.id.desc())
        .limit(1)
    )
    last_scan_job = (
        LastScanJob(
            id=last_job.id,
            status=last_job.status.value,
            started_at=last_job.started_at,
            finished_at=last_job.finished_at,
            hosts_found=last_job.hosts_found,
            error_message=last_job.error_message,
        )
        if last_job is not None
        else None
    )

    recent = (
        await db.scalars(
            select(ChangeEvent)
            .where(ChangeEvent.network_id == network.id)
            .order_by(ChangeEvent.detected_at.desc(), ChangeEvent.id.desc())
            .limit(RECENT_CHANGES_LIMIT)
        )
    ).all()

    return DashboardOut(
        network=NetworkOut.model_validate(network),
        hosts=HostSummary(total=total or 0, by_status=by_status),
        last_scan_job=last_scan_job,
        recent_changes=[ChangeEventOut.model_validate(e) for e in recent],
    )
