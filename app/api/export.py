from __future__ import annotations

import csv
import io
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Path, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession
from app.models import Host, Network, ScanJob, ScanJobStatus, ScanResult

router = APIRouter(tags=["export"])

_CSV_COLUMNS = [
    "host_id",
    "ip_address",
    "mac_address",
    "hostname",
    "os_info",
    "vendor",
    "status",
    "first_seen",
    "last_seen",
    "ports",
]


@router.get(
    "/networks/{network_id}/export.csv",
    response_class=StreamingResponse,
    summary="Export hosts and their open ports as CSV",
)
async def export_network_csv(
    network_id: Annotated[int, Path(ge=1)],
    user: CurrentUser,
    db: DbSession,
) -> StreamingResponse:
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

    hosts = list(
        (
            await db.scalars(
                select(Host)
                .where(Host.network_id == network_id)
                .order_by(Host.ip_address)
            )
        ).all()
    )
    ports_by_host = await _load_latest_ports(db, network_id)

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=_CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for host in hosts:
        writer.writerow(
            {
                "host_id": host.id,
                "ip_address": str(host.ip_address),
                "mac_address": host.mac_address or "",
                "hostname": host.hostname or "",
                "os_info": host.os_info or "",
                "vendor": host.vendor or "",
                "status": host.status.value,
                "first_seen": host.first_seen.isoformat() if host.first_seen else "",
                "last_seen": host.last_seen.isoformat() if host.last_seen else "",
                "ports": _format_ports(ports_by_host.get(host.id, [])),
            }
        )
    buf.seek(0)

    filename = f"network-{network_id}-hosts.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def _load_latest_ports(db, network_id: int) -> dict[int, list[dict[str, Any]]]:
    latest_job_id = await db.scalar(
        select(ScanJob.id)
        .where(
            ScanJob.network_id == network_id,
            ScanJob.status == ScanJobStatus.DONE,
        )
        .order_by(ScanJob.finished_at.desc().nullslast(), ScanJob.id.desc())
        .limit(1)
    )
    if latest_job_id is None:
        return {}

    rows = (
        await db.execute(
            select(ScanResult.host_id, ScanResult.ports_snapshot).where(
                ScanResult.scan_job_id == latest_job_id
            )
        )
    ).all()
    result: dict[int, list[dict[str, Any]]] = {}
    for host_id, ports_snapshot in rows:
        if isinstance(ports_snapshot, list):
            result[host_id] = ports_snapshot
    return result


def _format_ports(ports: list[dict[str, Any]]) -> str:
    open_ports = [p for p in ports if p.get("state") == "open"]
    open_ports.sort(
        key=lambda p: (int(p.get("port", 0)), str(p.get("protocol", "tcp")))
    )
    return ",".join(
        f"{p.get('port')}/{p.get('protocol', 'tcp')}" for p in open_ports
    )
