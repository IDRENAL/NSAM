from __future__ import annotations

import re
from typing import Final

import httpx

from app.redis_client import redis_client
from app.utils.logger import logger

OUI_CACHE_PREFIX: Final[str] = "oui:"
OUI_CACHE_TTL_SEC: Final[int] = 60 * 60 * 24 * 30
MAC_VENDOR_API_URL: Final[str] = "https://api.macvendors.com/"
LOOKUP_TIMEOUT_SEC: Final[float] = 3.0

_MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}[:\-]){5}[0-9A-Fa-f]{2}$")


def _normalize_oui(mac: str) -> str | None:
    if not _MAC_RE.match(mac):
        return None
    parts = mac.upper().replace("-", ":").split(":")
    return ":".join(parts[:3])


async def lookup_vendor(mac: str) -> str | None:
    """Return the vendor name for a MAC address, cached in Redis.

    Negative results are cached as empty strings so we do not re-hammer the
    upstream API for OUIs that are unknown.
    """
    oui = _normalize_oui(mac)
    if oui is None:
        return None

    cache_key = f"{OUI_CACHE_PREFIX}{oui}"
    cached = await redis_client.get(cache_key)
    if cached is not None:
        return cached or None

    vendor = await _fetch_vendor_from_api(oui)
    await redis_client.set(cache_key, vendor or "", ex=OUI_CACHE_TTL_SEC)
    return vendor


async def _fetch_vendor_from_api(oui: str) -> str | None:
    url = f"{MAC_VENDOR_API_URL}{oui}"
    try:
        async with httpx.AsyncClient(timeout=LOOKUP_TIMEOUT_SEC) as client:
            resp = await client.get(url)
    except httpx.HTTPError as exc:
        logger.warning("mac vendor lookup failed for {}: {}", oui, exc)
        return None

    if resp.status_code == 404:
        return None
    if resp.status_code == 200:
        text = resp.text.strip()
        return text or None

    logger.warning(
        "mac vendor lookup returned HTTP {} for {}: {}",
        resp.status_code,
        oui,
        resp.text[:200],
    )
    return None
