import os
from collections.abc import AsyncGenerator
from urllib.parse import urlparse, urlunparse

import asyncpg
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

_ORIG_DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+asyncpg://nsam:nsam@localhost:5432/nsam",
)
_TEST_DB_NAME = "netradar_test"


def _swap_db(url: str, db: str) -> str:
    parsed = urlparse(url)
    return urlunparse(parsed._replace(path=f"/{db}"))


os.environ["DATABASE_URL"] = _swap_db(_ORIG_DATABASE_URL, _TEST_DB_NAME)
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")

from app.database import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402


async def _admin_exec(sql: str) -> None:
    parsed = urlparse(_ORIG_DATABASE_URL)
    conn = await asyncpg.connect(
        host=parsed.hostname,
        port=parsed.port,
        user=parsed.username,
        password=parsed.password,
        database=parsed.path.lstrip("/") or "postgres",
    )
    try:
        await conn.execute(sql)
    finally:
        await conn.close()


@pytest_asyncio.fixture(scope="session")
async def test_db() -> AsyncGenerator[None, None]:
    await _admin_exec(f'DROP DATABASE IF EXISTS "{_TEST_DB_NAME}"')
    await _admin_exec(f'CREATE DATABASE "{_TEST_DB_NAME}"')
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield
    finally:
        await engine.dispose()
        await _admin_exec(f'DROP DATABASE IF EXISTS "{_TEST_DB_NAME}"')


@pytest_asyncio.fixture
async def test_client(test_db: None) -> AsyncGenerator[AsyncClient, None]:
    async with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            await conn.execute(table.delete())
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield client
