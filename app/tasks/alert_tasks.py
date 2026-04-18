from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import settings
from app.database import AsyncSessionLocal, engine
from app.models import ChangeEvent, Host, Network
from app.redis_client import pool as redis_pool, redis_client
from app.services.alerting import render_alert, send_email, send_telegram
from app.tasks.celery_app import celery_app
from app.utils.logger import logger

ALERT_DEDUP_KEY = "alert:sent:{event_id}"
ALERT_RATE_KEY = "alert:rate:{network_id}:{bucket}"


async def _run_and_dispose(coro):
    try:
        return await coro
    finally:
        try:
            await redis_pool.disconnect(inuse_connections=True)
        except Exception as exc:
            logger.warning("redis pool disconnect failed: {}", exc)
        await engine.dispose()


@celery_app.task(name="app.tasks.alert_tasks.send_alerts_task")
def send_alerts_task(network_id: int, change_event_ids: list[int]) -> dict:
    return asyncio.run(
        _run_and_dispose(_dispatch_alerts(network_id, change_event_ids))
    )


async def _dispatch_alerts(
    network_id: int, change_event_ids: list[int]
) -> dict:
    if not change_event_ids:
        return {"sent": 0, "skipped_dedup": 0, "rate_limited": 0}

    fresh_ids = await _filter_deduped(change_event_ids)
    if not fresh_ids:
        logger.info(
            "alerts: all {} events already notified (network_id={})",
            len(change_event_ids),
            network_id,
        )
        return {
            "sent": 0,
            "skipped_dedup": len(change_event_ids),
            "rate_limited": 0,
        }

    async with AsyncSessionLocal() as session:
        network = await session.scalar(
            select(Network)
            .options(selectinload(Network.user))
            .where(Network.id == network_id)
        )
        if network is None:
            logger.warning("alerts: network {} not found", network_id)
            return {"sent": 0, "skipped_dedup": 0, "rate_limited": 0}

        allowed_types = set(network.notify_on_types or [])
        events = list(
            (
                await session.scalars(
                    select(ChangeEvent).where(ChangeEvent.id.in_(fresh_ids))
                )
            ).all()
        )
        events = [e for e in events if e.event_type.value in allowed_types]
        if not events:
            logger.info(
                "alerts: no events match notify_on_types for network_id={}",
                network_id,
            )
            await _mark_sent(fresh_ids)
            return {
                "sent": 0,
                "skipped_dedup": len(change_event_ids) - len(fresh_ids),
                "rate_limited": 0,
            }

        host_ids = {e.host_id for e in events}
        hosts = list(
            (
                await session.scalars(select(Host).where(Host.id.in_(host_ids)))
            ).all()
        )
        hosts_by_id = {h.id: h for h in hosts}

    allowed = await _take_rate_budget(network_id, len(events))
    if allowed == 0:
        logger.warning(
            "alerts: rate limit hit for network_id={} ({}/hr); {} events dropped",
            network_id,
            settings.alert_rate_limit_per_hour,
            len(events),
        )
        return {
            "sent": 0,
            "skipped_dedup": len(change_event_ids) - len(fresh_ids),
            "rate_limited": len(events),
        }

    to_send = events[:allowed]
    rate_limited = len(events) - len(to_send)
    subject, body = render_alert(network, to_send, hosts_by_id)

    sent_channels: list[str] = []
    if network.alert_email_enabled and network.user.email:
        if await send_email(subject, body, network.user.email):
            sent_channels.append("email")
    if network.alert_telegram_enabled:
        if await send_telegram(f"{subject}\n\n{body}"):
            sent_channels.append("telegram")

    await _mark_sent([e.id for e in to_send])
    logger.info(
        "alerts: network_id={} events={} channels={} rate_limited={}",
        network_id,
        len(to_send),
        ",".join(sent_channels) or "none",
        rate_limited,
    )
    return {
        "sent": len(to_send),
        "skipped_dedup": len(change_event_ids) - len(fresh_ids),
        "rate_limited": rate_limited,
        "channels": sent_channels,
    }


async def _filter_deduped(event_ids: list[int]) -> list[int]:
    """Return event IDs that have not yet been notified.

    We atomically claim each ID via SET NX EX so concurrent workers cannot
    double-send. IDs already claimed are dropped.
    """
    fresh: list[int] = []
    ttl = settings.alert_dedup_ttl_sec
    for event_id in event_ids:
        key = ALERT_DEDUP_KEY.format(event_id=event_id)
        claimed = await redis_client.set(key, "1", nx=True, ex=ttl)
        if claimed:
            fresh.append(event_id)
    return fresh


async def _mark_sent(event_ids: list[int]) -> None:
    """No-op: filter already claims the key. Present for clarity / future hooks."""
    return


async def _take_rate_budget(network_id: int, requested: int) -> int:
    """Return how many of `requested` alerts fit within the per-hour budget.

    Uses a fixed hourly bucket counter: alert:rate:{network_id}:{YYYYMMDDHH}.
    INCRBY by requested, then trim back any overflow.
    """
    limit = settings.alert_rate_limit_per_hour
    if limit <= 0:
        return requested

    bucket = datetime.now(timezone.utc).strftime("%Y%m%d%H")
    key = ALERT_RATE_KEY.format(network_id=network_id, bucket=bucket)

    new_total = await redis_client.incrby(key, requested)
    await redis_client.expire(key, 3600)

    if new_total <= limit:
        return requested

    overflow = new_total - limit
    if overflow >= requested:
        await redis_client.decrby(key, requested)
        return 0
    await redis_client.decrby(key, overflow)
    return requested - overflow
