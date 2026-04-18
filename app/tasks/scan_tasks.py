from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal, engine
from app.models import (
    Host,
    HostStatus,
    Network,
    ScanJob,
    ScanJobStatus,
    ScanResult,
)
from app.redis_client import pool as redis_pool, redis_client
from app.services.diff import HostSnapshot, diff_scans
from app.services.scanner import ScannedHost, scan_target
from app.tasks.celery_app import celery_app
from app.utils.logger import logger
from app.utils.mac_vendor import lookup_vendor


def scan_channel(job_id: int) -> str:
    return f"scan:{job_id}"


async def _publish(job_id: int, payload: dict[str, Any]) -> None:
    try:
        await redis_client.publish(scan_channel(job_id), json.dumps(payload))
    except Exception as exc:
        logger.warning("redis publish failed for job {}: {}", job_id, exc)

ACTIVE_SCAN_STATUSES: tuple[ScanJobStatus, ...] = (
    ScanJobStatus.PENDING,
    ScanJobStatus.RUNNING,
)


async def _run_and_dispose(coro):
    """Run coro then dispose async connection pools so they don't leak across loops.

    Each Celery invocation starts a fresh event loop via asyncio.run(). Module-level
    async clients (SQLAlchemy engine, redis.asyncio) cache connections tied to whatever
    loop first used them — if we reuse those from a new loop we hit
    "Future attached to a different loop". Closing them here resets both pools cleanly.
    """
    try:
        return await coro
    finally:
        try:
            await redis_pool.disconnect(inuse_connections=True)
        except Exception as exc:
            logger.warning("redis pool disconnect failed: {}", exc)
        await engine.dispose()


@celery_app.task(name="app.tasks.scan_tasks.scan_network_task")
def scan_network_task(scan_job_id: int) -> dict:
    """Celery entry point. Runs the async scan pipeline for a pre-created ScanJob."""
    return asyncio.run(_run_and_dispose(_run_scan_network(scan_job_id)))


@celery_app.task(name="app.tasks.scan_tasks.check_pending_scans")
def check_pending_scans() -> dict:
    """Periodic task: queue scans for networks whose interval has elapsed."""
    return asyncio.run(_run_and_dispose(_check_pending_scans()))


async def _check_pending_scans() -> dict:
    now = datetime.now(timezone.utc)
    queued: list[int] = []

    async with AsyncSessionLocal() as session:
        networks = list(
            (
                await session.scalars(
                    select(Network).where(Network.is_active.is_(True)),
                )
            ).all()
        )

        due = [
            n
            for n in networks
            if n.last_scanned_at is None
            or n.last_scanned_at + timedelta(minutes=n.scan_interval_min) < now
        ]
        if not due:
            return {"queued": []}

        due_ids = [n.id for n in due]
        busy_ids = set(
            (
                await session.scalars(
                    select(ScanJob.network_id).where(
                        ScanJob.network_id.in_(due_ids),
                        ScanJob.status.in_(ACTIVE_SCAN_STATUSES),
                    )
                )
            ).all()
        )

        for network in due:
            if network.id in busy_ids:
                continue
            job = ScanJob(network_id=network.id, status=ScanJobStatus.PENDING)
            session.add(job)
            await session.flush()
            queued.append(job.id)

        await session.commit()

    for job_id in queued:
        scan_network_task.delay(job_id)

    logger.info("check_pending_scans queued {} scans", len(queued))
    return {"queued": queued}


async def _run_scan_network(scan_job_id: int) -> dict:
    network_id = await _start_scan_job(scan_job_id)
    await _publish(
        scan_job_id,
        {"event": "started", "job_id": scan_job_id, "network_id": network_id},
    )

    try:
        subnet = await _load_network_subnet(network_id)
        scanned_hosts = await asyncio.to_thread(scan_target, subnet)
        await _enrich_vendors(scanned_hosts)
        await _persist_scan_results(network_id, scan_job_id, scanned_hosts)
    except Exception as exc:
        logger.exception(
            "scan_network_task failed: scan_job_id={} network_id={}",
            scan_job_id,
            network_id,
        )
        await _mark_scan_job_failed(scan_job_id, str(exc))
        await _publish(
            scan_job_id,
            {"event": "failed", "job_id": scan_job_id, "error": str(exc)},
        )
        raise

    await _publish(
        scan_job_id,
        {
            "event": "done",
            "job_id": scan_job_id,
            "hosts_found": len(scanned_hosts),
        },
    )
    return {"scan_job_id": scan_job_id, "hosts_found": len(scanned_hosts)}


async def _start_scan_job(scan_job_id: int) -> int:
    async with AsyncSessionLocal() as session:
        job = await session.get(ScanJob, scan_job_id)
        if job is None:
            raise ValueError(f"ScanJob {scan_job_id} not found")
        job.status = ScanJobStatus.RUNNING
        job.started_at = datetime.now(timezone.utc)
        await session.commit()
        return job.network_id


async def _load_network_subnet(network_id: int) -> str:
    async with AsyncSessionLocal() as session:
        network = await session.get(Network, network_id)
        if network is None:
            raise ValueError(f"Network {network_id} not found")
        return str(network.subnet)


async def _persist_scan_results(
    network_id: int,
    scan_job_id: int,
    scanned_hosts: list[ScannedHost],
) -> None:
    async with AsyncSessionLocal() as session:
        prev_snapshots = await _load_prev_snapshots(session, network_id, scan_job_id)

        curr_snapshots: list[HostSnapshot] = []
        for scanned in scanned_hosts:
            host_id = await _upsert_host(session, network_id, scanned)
            ports = list(scanned.ports)
            session.add(
                ScanResult(
                    scan_job_id=scan_job_id,
                    host_id=host_id,
                    ports_snapshot=ports,
                )
            )
            curr_snapshots.append(
                HostSnapshot(host_id=host_id, os_info=scanned.os_info, ports=ports)
            )
            await _publish(
                scan_job_id,
                {
                    "event": "host_found",
                    "job_id": scan_job_id,
                    "host": {
                        "host_id": host_id,
                        "ip": scanned.ip_address,
                        "mac": scanned.mac_address,
                        "hostname": scanned.hostname,
                        "os_info": scanned.os_info,
                        "vendor": scanned.vendor,
                        "ports": ports,
                    },
                },
            )

        events = diff_scans(
            prev_snapshots.values(),
            curr_snapshots,
            network_id=network_id,
        )
        for event in events:
            session.add(event)

        job = await session.get(ScanJob, scan_job_id)
        job.status = ScanJobStatus.DONE
        job.finished_at = datetime.now(timezone.utc)
        job.hosts_found = len(scanned_hosts)

        network = await session.get(Network, network_id)
        network.last_scanned_at = datetime.now(timezone.utc)

        await session.commit()
        event_ids = [e.id for e in events]

    try:
        await redis_client.delete(f"dashboard:{network_id}")
    except Exception as exc:
        logger.warning("dashboard cache invalidation failed: {}", exc)

    logger.info(
        "scan persisted: scan_job_id={} hosts={} change_events={}",
        scan_job_id,
        len(scanned_hosts),
        len(events),
    )

    if event_ids:
        from app.tasks.alert_tasks import send_alerts_task

        send_alerts_task.delay(network_id, event_ids)


async def _load_prev_snapshots(
    session: AsyncSession,
    network_id: int,
    current_scan_job_id: int,
) -> dict[int, HostSnapshot]:
    """Capture the previous scan's per-host snapshots (ports + os_info).

    os_info is read from Host *before* upsert runs — at that moment Host.os_info
    still reflects what the previous scan wrote, which is exactly the "old" value
    we need for OS_CHANGED detection.
    """
    prev_job_id = await session.scalar(
        select(ScanJob.id)
        .where(
            ScanJob.network_id == network_id,
            ScanJob.id != current_scan_job_id,
            ScanJob.status == ScanJobStatus.DONE,
        )
        .order_by(ScanJob.finished_at.desc())
        .limit(1)
    )
    if prev_job_id is None:
        return {}

    rows = (
        await session.execute(
            select(ScanResult.host_id, ScanResult.ports_snapshot, Host.os_info)
            .join(Host, Host.id == ScanResult.host_id)
            .where(ScanResult.scan_job_id == prev_job_id)
        )
    ).all()

    snapshots: dict[int, HostSnapshot] = {}
    for host_id, ports_snapshot, os_info in rows:
        ports = ports_snapshot if isinstance(ports_snapshot, list) else []
        snapshots[host_id] = HostSnapshot(
            host_id=host_id, os_info=os_info, ports=ports
        )
    return snapshots


async def _upsert_host(
    session: AsyncSession,
    network_id: int,
    scanned: ScannedHost,
) -> int:
    now = datetime.now(timezone.utc)

    if scanned.mac_address:
        stmt = select(Host).where(
            Host.network_id == network_id,
            Host.mac_address == scanned.mac_address,
        )
        existing = (await session.execute(stmt)).scalar_one_or_none()
        if existing is not None:
            existing.ip_address = scanned.ip_address
            existing.hostname = scanned.hostname
            existing.os_info = scanned.os_info
            existing.vendor = scanned.vendor
            existing.last_seen = now
            existing.status = HostStatus.ACTIVE
            await session.flush()
            return existing.id

    insert_stmt = pg_insert(Host).values(
        network_id=network_id,
        ip_address=scanned.ip_address,
        mac_address=scanned.mac_address,
        hostname=scanned.hostname,
        os_info=scanned.os_info,
        vendor=scanned.vendor,
        status=HostStatus.NEW.value,
        first_seen=now,
        last_seen=now,
    )
    upsert_stmt = insert_stmt.on_conflict_do_update(
        index_elements=["network_id", "ip_address"],
        set_={
            "mac_address": insert_stmt.excluded.mac_address,
            "hostname": insert_stmt.excluded.hostname,
            "os_info": insert_stmt.excluded.os_info,
            "vendor": insert_stmt.excluded.vendor,
            "last_seen": insert_stmt.excluded.last_seen,
            "status": HostStatus.ACTIVE.value,
        },
    ).returning(Host.id)
    host_id = (await session.execute(upsert_stmt)).scalar_one()
    return host_id


async def _enrich_vendors(scanned_hosts: list[ScannedHost]) -> None:
    missing = [h for h in scanned_hosts if h.mac_address and not h.vendor]
    if not missing:
        return

    results = await asyncio.gather(
        *(lookup_vendor(h.mac_address) for h in missing),
        return_exceptions=True,
    )
    for host, vendor in zip(missing, results, strict=True):
        if isinstance(vendor, BaseException):
            logger.warning("lookup_vendor raised for {}: {}", host.mac_address, vendor)
            continue
        if vendor:
            host.vendor = vendor


async def _mark_scan_job_failed(scan_job_id: int, error_message: str) -> None:
    async with AsyncSessionLocal() as session:
        job = await session.get(ScanJob, scan_job_id)
        if job is None:
            return
        job.status = ScanJobStatus.FAILED
        job.error_message = error_message
        job.finished_at = datetime.now(timezone.utc)
        await session.commit()
