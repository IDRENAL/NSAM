from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class ChangeEventType(StrEnum):
    HOST_APPEARED = "HOST_APPEARED"
    HOST_DISAPPEARED = "HOST_DISAPPEARED"
    PORT_OPENED = "PORT_OPENED"
    PORT_CLOSED = "PORT_CLOSED"
    OS_CHANGED = "OS_CHANGED"


@dataclass
class ChangeEvent:
    network_id: int
    host_id: int
    event_type: ChangeEventType
    old_value: str | None = None
    new_value: str | None = None


@dataclass(frozen=True)
class HostSnapshot:
    """Pure-data snapshot of a host's state used for diffing.

    `ports` is a list of dicts shaped like nmap parser output: each entry
    has at least `port`, `protocol`, `state` (and optionally `service`,
    `version`). Only ports with `state == "open"` participate in the diff.
    """

    host_id: int
    os_info: str | None
    ports: list[dict[str, Any]]


def diff_scans(
    prev_results: Iterable[HostSnapshot],
    curr_results: Iterable[HostSnapshot],
    *,
    network_id: int,
) -> list[ChangeEvent]:
    prev_by_host = {s.host_id: s for s in prev_results}
    curr_by_host = {s.host_id: s for s in curr_results}

    events: list[ChangeEvent] = []

    for host_id in curr_by_host:
        if host_id not in prev_by_host:
            events.append(
                ChangeEvent(
                    network_id=network_id,
                    host_id=host_id,
                    event_type=ChangeEventType.HOST_APPEARED,
                )
            )

    for host_id in prev_by_host:
        if host_id not in curr_by_host:
            events.append(
                ChangeEvent(
                    network_id=network_id,
                    host_id=host_id,
                    event_type=ChangeEventType.HOST_DISAPPEARED,
                )
            )

    for host_id, curr in curr_by_host.items():
        prev = prev_by_host.get(host_id)
        if prev is None:
            continue
        events.extend(_diff_ports(network_id, host_id, prev.ports, curr.ports))
        if prev.os_info != curr.os_info:
            events.append(
                ChangeEvent(
                    network_id=network_id,
                    host_id=host_id,
                    event_type=ChangeEventType.OS_CHANGED,
                    old_value=prev.os_info,
                    new_value=curr.os_info,
                )
            )

    return events


def _diff_ports(
    network_id: int,
    host_id: int,
    prev_ports: list[dict[str, Any]],
    curr_ports: list[dict[str, Any]],
) -> list[ChangeEvent]:
    prev_open = _index_open_ports(prev_ports)
    curr_open = _index_open_ports(curr_ports)

    events: list[ChangeEvent] = []

    for key, port in curr_open.items():
        if key in prev_open:
            continue
        events.append(
            ChangeEvent(
                network_id=network_id,
                host_id=host_id,
                event_type=ChangeEventType.PORT_OPENED,
                new_value=_serialize_port(port),
            )
        )

    for key, port in prev_open.items():
        if key in curr_open:
            continue
        events.append(
            ChangeEvent(
                network_id=network_id,
                host_id=host_id,
                event_type=ChangeEventType.PORT_CLOSED,
                old_value=_serialize_port(port),
            )
        )

    return events


def _index_open_ports(
    snapshot: list[dict[str, Any]],
) -> dict[tuple[int, str], dict[str, Any]]:
    indexed: dict[tuple[int, str], dict[str, Any]] = {}
    for port in snapshot or []:
        if port.get("state") != "open":
            continue
        port_num = port.get("port")
        if port_num is None:
            continue
        protocol = str(port.get("protocol", "tcp"))
        indexed[(int(port_num), protocol)] = port
    return indexed


def _serialize_port(port: dict[str, Any]) -> str:
    return json.dumps(port, separators=(",", ":"), sort_keys=True)
