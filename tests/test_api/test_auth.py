from datetime import datetime, timedelta, timezone

import jwt
import pytest
from httpx import AsyncClient

from app.config import settings

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_register(test_client: AsyncClient) -> None:
    r = await test_client.post(
        "/auth/register",
        json={"email": "a@b.io", "password": "passw0rd"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "a@b.io"
    assert body["is_active"] is True
    assert isinstance(body["id"], int)


async def test_register_duplicate_email(test_client: AsyncClient) -> None:
    payload = {"email": "dup@b.io", "password": "passw0rd"}
    await test_client.post("/auth/register", json=payload)
    r = await test_client.post("/auth/register", json=payload)
    assert r.status_code == 409


async def test_register_invalid_email(test_client: AsyncClient) -> None:
    r = await test_client.post(
        "/auth/register",
        json={"email": "not-an-email", "password": "passw0rd"},
    )
    assert r.status_code == 422


async def test_login_success(test_client: AsyncClient) -> None:
    await test_client.post(
        "/auth/register",
        json={"email": "l@b.io", "password": "passw0rd"},
    )
    r = await test_client.post(
        "/auth/login",
        json={"email": "l@b.io", "password": "passw0rd"},
    )
    assert r.status_code == 200
    tokens = r.json()
    assert tokens["token_type"] == "bearer"
    assert tokens["access_token"]
    assert tokens["refresh_token"]


async def test_login_wrong_password(test_client: AsyncClient) -> None:
    await test_client.post(
        "/auth/register",
        json={"email": "x@b.io", "password": "passw0rd"},
    )
    r = await test_client.post(
        "/auth/login",
        json={"email": "x@b.io", "password": "wrongpass"},
    )
    assert r.status_code == 401


async def test_login_unknown_user(test_client: AsyncClient) -> None:
    r = await test_client.post(
        "/auth/login",
        json={"email": "ghost@b.io", "password": "passw0rd"},
    )
    assert r.status_code == 401


async def test_refresh_success(test_client: AsyncClient) -> None:
    await test_client.post(
        "/auth/register",
        json={"email": "r@b.io", "password": "passw0rd"},
    )
    login = await test_client.post(
        "/auth/login",
        json={"email": "r@b.io", "password": "passw0rd"},
    )
    refresh_token = login.json()["refresh_token"]
    r = await test_client.post(
        "/auth/refresh",
        json={"refresh_token": refresh_token},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["access_token"]
    assert body["refresh_token"]


async def test_refresh_rejects_access_token(test_client: AsyncClient) -> None:
    await test_client.post(
        "/auth/register",
        json={"email": "r2@b.io", "password": "passw0rd"},
    )
    login = await test_client.post(
        "/auth/login",
        json={"email": "r2@b.io", "password": "passw0rd"},
    )
    access_token = login.json()["access_token"]
    r = await test_client.post(
        "/auth/refresh",
        json={"refresh_token": access_token},
    )
    assert r.status_code == 401


async def test_refresh_invalid_token(test_client: AsyncClient) -> None:
    r = await test_client.post(
        "/auth/refresh",
        json={"refresh_token": "garbage"},
    )
    assert r.status_code == 401


async def test_expired_access_token_rejected(test_client: AsyncClient) -> None:
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    expired = jwt.encode(
        {
            "sub": "1",
            "type": "access",
            "iat": past - timedelta(minutes=5),
            "exp": past,
        },
        settings.secret_key,
        algorithm=settings.jwt_algorithm,
    )
    r = await test_client.get(
        "/networks",
        headers={"Authorization": f"Bearer {expired}"},
    )
    assert r.status_code == 401
