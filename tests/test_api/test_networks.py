import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _auth(client: AsyncClient, email: str = "u@t.io", password: str = "passw0rd") -> dict[str, str]:
    await client.post("/auth/register", json={"email": email, "password": password})
    r = await client.post("/auth/login", json={"email": email, "password": password})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def test_create_network(test_client: AsyncClient) -> None:
    headers = await _auth(test_client)
    r = await test_client.post(
        "/networks",
        json={"name": "home", "subnet": "192.168.1.0/24"},
        headers=headers,
    )
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "home"
    assert body["subnet"] == "192.168.1.0/24"
    assert body["scan_interval_min"] == 15
    assert body["is_active"] is True
    assert body["last_scanned_at"] is None


async def test_create_network_with_custom_params(test_client: AsyncClient) -> None:
    headers = await _auth(test_client)
    r = await test_client.post(
        "/networks",
        json={
            "name": "office",
            "subnet": "10.0.0.0/16",
            "scan_interval_min": 60,
            "is_active": False,
        },
        headers=headers,
    )
    assert r.status_code == 201
    body = r.json()
    assert body["scan_interval_min"] == 60
    assert body["is_active"] is False


async def test_create_network_invalid_subnet(test_client: AsyncClient) -> None:
    headers = await _auth(test_client)
    r = await test_client.post(
        "/networks",
        json={"name": "bad", "subnet": "not-a-cidr"},
        headers=headers,
    )
    assert r.status_code == 422


async def test_create_network_interval_out_of_range(test_client: AsyncClient) -> None:
    headers = await _auth(test_client)
    r = await test_client.post(
        "/networks",
        json={"name": "x", "subnet": "10.0.0.0/24", "scan_interval_min": 0},
        headers=headers,
    )
    assert r.status_code == 422


async def test_create_network_requires_auth(test_client: AsyncClient) -> None:
    r = await test_client.post(
        "/networks",
        json={"name": "x", "subnet": "10.0.0.0/24"},
    )
    assert r.status_code == 401


async def test_list_networks_only_current_user(test_client: AsyncClient) -> None:
    h1 = await _auth(test_client, "u1@t.io")
    h2 = await _auth(test_client, "u2@t.io")
    await test_client.post(
        "/networks",
        json={"name": "lan", "subnet": "10.0.0.0/24"},
        headers=h1,
    )
    r1 = await test_client.get("/networks", headers=h1)
    r2 = await test_client.get("/networks", headers=h2)
    assert r1.status_code == 200
    assert [n["name"] for n in r1.json()] == ["lan"]
    assert r2.json() == []


async def test_delete_own_network(test_client: AsyncClient) -> None:
    headers = await _auth(test_client)
    created = await test_client.post(
        "/networks",
        json={"name": "n", "subnet": "10.0.0.0/24"},
        headers=headers,
    )
    nid = created.json()["id"]
    r = await test_client.delete(f"/networks/{nid}", headers=headers)
    assert r.status_code == 204
    r = await test_client.get("/networks", headers=headers)
    assert r.json() == []


async def test_delete_missing_network_returns_404(test_client: AsyncClient) -> None:
    headers = await _auth(test_client)
    r = await test_client.delete("/networks/9999", headers=headers)
    assert r.status_code == 404


async def test_delete_other_user_network_returns_404(test_client: AsyncClient) -> None:
    h1 = await _auth(test_client, "o1@t.io")
    h2 = await _auth(test_client, "o2@t.io")
    created = await test_client.post(
        "/networks",
        json={"name": "n", "subnet": "10.0.0.0/24"},
        headers=h1,
    )
    nid = created.json()["id"]
    r = await test_client.delete(f"/networks/{nid}", headers=h2)
    assert r.status_code == 404
    check = await test_client.get("/networks", headers=h1)
    assert len(check.json()) == 1
