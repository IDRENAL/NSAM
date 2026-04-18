from __future__ import annotations

import asyncio
import json
import smtplib
from collections.abc import Iterable
from email.mime.text import MIMEText
from typing import Final

import httpx

from app.config import settings
from app.models import ChangeEvent, ChangeEventType, Host, Network
from app.utils.logger import logger

SMTP_TIMEOUT_SEC: Final[float] = 10.0
TELEGRAM_TIMEOUT_SEC: Final[float] = 5.0
TELEGRAM_API_URL: Final[str] = "https://api.telegram.org"


def render_alert(
    network: Network,
    events: list[ChangeEvent],
    hosts_by_id: dict[int, Host],
) -> tuple[str, str]:
    subject = f"[NSAM] {len(events)} change(s) in '{network.name}' ({network.subnet})"
    lines = [
        f"Network: {network.name} ({network.subnet})",
        f"Changes detected: {len(events)}",
        "",
    ]
    for event in events:
        host = hosts_by_id.get(event.host_id)
        host_label = host.ip_address if host is not None else f"host#{event.host_id}"
        lines.append(_render_event_line(event, host_label))
    return subject, "\n".join(lines) + "\n"


def _render_event_line(event: ChangeEvent, host_label: str) -> str:
    etype = event.event_type
    if etype == ChangeEventType.HOST_APPEARED:
        return f"- New host: {host_label}"
    if etype == ChangeEventType.HOST_DISAPPEARED:
        return f"- Host disappeared: {host_label}"
    if etype == ChangeEventType.OS_CHANGED:
        return f"- OS changed on {host_label}: {event.old_value or '?'} -> {event.new_value or '?'}"
    if etype == ChangeEventType.PORT_OPENED:
        return f"- Port opened on {host_label}: {_port_brief(event.new_value)}"
    if etype == ChangeEventType.PORT_CLOSED:
        return f"- Port closed on {host_label}: {_port_brief(event.old_value)}"
    return f"- {etype.value} on {host_label}"


def _port_brief(payload: str | None) -> str:
    if not payload:
        return "?"
    try:
        data = json.loads(payload)
    except (ValueError, TypeError):
        return payload
    port = data.get("port", "?")
    proto = data.get("protocol", "tcp")
    service = data.get("service")
    return f"{port}/{proto}" + (f" ({service})" if service else "")


async def send_email(subject: str, body: str, to: str) -> bool:
    if not settings.smtp_host or not settings.smtp_from:
        logger.debug("SMTP not configured; skipping email to {}", to)
        return False
    try:
        await asyncio.to_thread(_smtp_send, subject, body, to)
    except Exception as exc:
        logger.warning("email send failed to {}: {}", to, exc)
        return False
    return True


def _smtp_send(subject: str, body: str, to: str) -> None:
    msg = MIMEText(body, _charset="utf-8")
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from or ""
    msg["To"] = to

    with smtplib.SMTP(
        settings.smtp_host, settings.smtp_port, timeout=SMTP_TIMEOUT_SEC
    ) as smtp:
        smtp.ehlo()
        if settings.smtp_use_tls:
            smtp.starttls()
            smtp.ehlo()
        if settings.smtp_user and settings.smtp_password:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(msg)


async def send_telegram(text: str) -> bool:
    token = settings.telegram_bot_token
    chat_id = settings.telegram_chat_id
    if not token or not chat_id:
        logger.debug("Telegram not configured; skipping message")
        return False

    url = f"{TELEGRAM_API_URL}/bot{token}/sendMessage"
    payload = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
    try:
        async with httpx.AsyncClient(timeout=TELEGRAM_TIMEOUT_SEC) as client:
            resp = await client.post(url, json=payload)
    except httpx.HTTPError as exc:
        logger.warning("telegram send failed: {}", exc)
        return False

    if resp.status_code != 200:
        logger.warning(
            "telegram send returned HTTP {}: {}", resp.status_code, resp.text[:200]
        )
        return False
    return True


def collect_host_ids(events: Iterable[ChangeEvent]) -> set[int]:
    return {e.host_id for e in events}
