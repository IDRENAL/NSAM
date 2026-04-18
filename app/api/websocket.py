from __future__ import annotations

import asyncio
import contextlib
from typing import Final

import jwt
from fastapi import APIRouter, Path, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select
from starlette.websockets import WebSocketState

from app.database import AsyncSessionLocal
from app.models import Network, ScanJob, User
from app.redis_client import redis_client
from app.tasks.scan_tasks import scan_channel
from app.utils.logger import logger
from app.utils.security import decode_token

router = APIRouter(tags=["ws"])

SCAN_STREAM_TIMEOUT_SEC: Final[int] = 30 * 60


class ConnectionManager:
    """In-process fanout of scan events to active WebSocket clients.

    Cross-process fanout is handled by Redis Pub/Sub — every FastAPI worker
    subscribes independently and broadcasts to its own local clients.
    """

    def __init__(self) -> None:
        self._conns: dict[int, set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def connect(self, job_id: int, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._conns.setdefault(job_id, set()).add(ws)

    async def disconnect(self, job_id: int, ws: WebSocket) -> None:
        async with self._lock:
            clients = self._conns.get(job_id)
            if clients is None:
                return
            clients.discard(ws)
            if not clients:
                self._conns.pop(job_id, None)

    async def broadcast(self, job_id: int, message: str) -> None:
        async with self._lock:
            clients = list(self._conns.get(job_id, ()))
        for ws in clients:
            try:
                await ws.send_text(message)
            except Exception as exc:
                logger.warning("ws send failed (job {}): {}", job_id, exc)


manager = ConnectionManager()


async def _authenticate(token: str) -> int | None:
    try:
        payload = decode_token(token, expected_type="access")
        return int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        return None


async def _user_owns_job(user_id: int, job_id: int) -> bool:
    async with AsyncSessionLocal() as session:
        row = await session.scalar(
            select(ScanJob.id)
            .join(Network, Network.id == ScanJob.network_id)
            .where(ScanJob.id == job_id, Network.user_id == user_id)
        )
        user = await session.scalar(select(User).where(User.id == user_id))
        return row is not None and user is not None and user.is_active


async def _forward_redis_to_ws(job_id: int, ws: WebSocket) -> None:
    """Subscribe to scan:{job_id} and forward every message to the socket."""
    pubsub = redis_client.pubsub()
    channel = scan_channel(job_id)
    await pubsub.subscribe(channel)
    try:
        async for msg in pubsub.listen():
            if msg.get("type") != "message":
                continue
            data = msg.get("data")
            if data is None:
                continue
            await ws.send_text(data if isinstance(data, str) else data.decode())
    finally:
        with contextlib.suppress(Exception):
            await pubsub.unsubscribe(channel)
        with contextlib.suppress(Exception):
            await pubsub.aclose()


async def _drain_client(ws: WebSocket) -> None:
    """Block until the client closes or sends anything; used as a disconnect sentinel."""
    while True:
        await ws.receive_text()


@router.websocket("/ws/scan/{job_id}")
async def scan_stream(
    websocket: WebSocket,
    job_id: int = Path(ge=1),
    token: str = Query(...),
) -> None:
    user_id = await _authenticate(token)
    if user_id is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    if not await _user_owns_job(user_id, job_id):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await manager.connect(job_id, websocket)
    forward_task = asyncio.create_task(_forward_redis_to_ws(job_id, websocket))
    drain_task = asyncio.create_task(_drain_client(websocket))

    try:
        done, _ = await asyncio.wait(
            {forward_task, drain_task},
            timeout=SCAN_STREAM_TIMEOUT_SEC,
            return_when=asyncio.FIRST_COMPLETED,
        )
        if not done:
            logger.info("ws scan stream timed out after {}s (job {})", SCAN_STREAM_TIMEOUT_SEC, job_id)
    except WebSocketDisconnect:
        pass
    finally:
        for task in (forward_task, drain_task):
            if not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
        await manager.disconnect(job_id, websocket)
        if websocket.client_state != WebSocketState.DISCONNECTED:
            with contextlib.suppress(Exception):
                await websocket.close()
