from __future__ import annotations

import json
from typing import Any

from app.models import ChangeEvent, ChangeEventType
from app.services.diff import HostSnapshot, diff_scans

NETWORK_ID = 42


def _port(
    port: int,
    *,
    state: str = "open",
    protocol: str = "tcp",
    **extra: Any,
) -> dict[str, Any]:
    entry: dict[str, Any] = {"port": port, "protocol": protocol, "state": state}
    entry.update(extra)
    return entry


def _snap(
    host_id: int,
    os_info: str | None = None,
    ports: list[dict[str, Any]] | None = None,
) -> HostSnapshot:
    return HostSnapshot(host_id=host_id, os_info=os_info, ports=ports or [])


def _by_type(events: list[ChangeEvent]) -> dict[ChangeEventType, list[ChangeEvent]]:
    grouped: dict[ChangeEventType, list[ChangeEvent]] = {}
    for event in events:
        grouped.setdefault(event.event_type, []).append(event)
    return grouped


def test_both_empty_no_events() -> None:
    assert diff_scans([], [], network_id=NETWORK_ID) == []


def test_empty_prev_all_hosts_appear() -> None:
    curr = [_snap(1), _snap(2)]
    events = diff_scans([], curr, network_id=NETWORK_ID)

    assert len(events) == 2
    assert {e.host_id for e in events} == {1, 2}
    assert all(e.event_type == ChangeEventType.HOST_APPEARED for e in events)
    assert all(e.network_id == NETWORK_ID for e in events)


def test_empty_curr_all_hosts_disappear() -> None:
    prev = [_snap(1), _snap(2)]
    events = diff_scans(prev, [], network_id=NETWORK_ID)

    assert len(events) == 2
    assert {e.host_id for e in events} == {1, 2}
    assert all(e.event_type == ChangeEventType.HOST_DISAPPEARED for e in events)


def test_identical_snapshots_produce_no_events() -> None:
    snap = _snap(1, os_info="Linux 5.x", ports=[_port(22), _port(80)])
    assert diff_scans([snap], [snap], network_id=NETWORK_ID) == []


def test_new_host_among_existing_emits_only_host_appeared() -> None:
    prev = [_snap(1)]
    curr = [_snap(1), _snap(2, ports=[_port(22), _port(80)])]
    events = diff_scans(prev, curr, network_id=NETWORK_ID)

    # New host should yield a single HOST_APPEARED, not per-port PORT_OPENED noise.
    assert len(events) == 1
    assert events[0].event_type == ChangeEventType.HOST_APPEARED
    assert events[0].host_id == 2


def test_missing_host_emits_only_host_disappeared() -> None:
    prev = [_snap(1), _snap(2, ports=[_port(22)])]
    curr = [_snap(1)]
    events = diff_scans(prev, curr, network_id=NETWORK_ID)

    assert len(events) == 1
    assert events[0].event_type == ChangeEventType.HOST_DISAPPEARED
    assert events[0].host_id == 2


def test_port_opened_emits_event_with_new_value() -> None:
    prev = [_snap(1, ports=[_port(22)])]
    curr = [_snap(1, ports=[_port(22), _port(80, service="http")])]
    events = diff_scans(prev, curr, network_id=NETWORK_ID)

    assert len(events) == 1
    event = events[0]
    assert event.event_type == ChangeEventType.PORT_OPENED
    assert event.host_id == 1
    assert event.old_value is None
    payload = json.loads(event.new_value)
    assert payload["port"] == 80
    assert payload["service"] == "http"


def test_port_closed_emits_event_with_old_value() -> None:
    prev = [_snap(1, ports=[_port(22), _port(80, service="http")])]
    curr = [_snap(1, ports=[_port(22)])]
    events = diff_scans(prev, curr, network_id=NETWORK_ID)

    assert len(events) == 1
    event = events[0]
    assert event.event_type == ChangeEventType.PORT_CLOSED
    assert event.new_value is None
    payload = json.loads(event.old_value)
    assert payload["port"] == 80


def test_filtered_to_open_is_port_opened() -> None:
    prev = [_snap(1, ports=[_port(22, state="filtered")])]
    curr = [_snap(1, ports=[_port(22, state="open")])]
    events = diff_scans(prev, curr, network_id=NETWORK_ID)

    assert len(events) == 1
    assert events[0].event_type == ChangeEventType.PORT_OPENED


def test_open_to_closed_is_port_closed() -> None:
    prev = [_snap(1, ports=[_port(22, state="open")])]
    curr = [_snap(1, ports=[_port(22, state="closed")])]
    events = diff_scans(prev, curr, network_id=NETWORK_ID)

    assert len(events) == 1
    assert events[0].event_type == ChangeEventType.PORT_CLOSED


def test_non_open_state_in_both_sides_is_ignored() -> None:
    prev = [_snap(1, ports=[_port(22, state="filtered")])]
    curr = [_snap(1, ports=[_port(22, state="closed")])]
    assert diff_scans(prev, curr, network_id=NETWORK_ID) == []


def test_same_port_different_protocol_is_distinct() -> None:
    prev = [_snap(1, ports=[_port(53, protocol="tcp")])]
    curr = [
        _snap(
            1,
            ports=[_port(53, protocol="tcp"), _port(53, protocol="udp")],
        )
    ]
    events = diff_scans(prev, curr, network_id=NETWORK_ID)

    assert len(events) == 1
    assert events[0].event_type == ChangeEventType.PORT_OPENED
    assert json.loads(events[0].new_value)["protocol"] == "udp"


def test_os_changed_value_to_value() -> None:
    prev = [_snap(1, os_info="Linux 5.x")]
    curr = [_snap(1, os_info="Linux 6.x")]
    events = diff_scans(prev, curr, network_id=NETWORK_ID)

    assert len(events) == 1
    event = events[0]
    assert event.event_type == ChangeEventType.OS_CHANGED
    assert event.old_value == "Linux 5.x"
    assert event.new_value == "Linux 6.x"


def test_os_changed_none_to_value() -> None:
    prev = [_snap(1, os_info=None)]
    curr = [_snap(1, os_info="Linux 6.x")]
    events = diff_scans(prev, curr, network_id=NETWORK_ID)

    assert len(events) == 1
    assert events[0].old_value is None
    assert events[0].new_value == "Linux 6.x"


def test_os_changed_value_to_none() -> None:
    prev = [_snap(1, os_info="Linux 6.x")]
    curr = [_snap(1, os_info=None)]
    events = diff_scans(prev, curr, network_id=NETWORK_ID)

    assert len(events) == 1
    assert events[0].old_value == "Linux 6.x"
    assert events[0].new_value is None


def test_combined_changes_for_single_host() -> None:
    prev = [_snap(1, os_info="Linux", ports=[_port(22), _port(80)])]
    curr = [_snap(1, os_info="Windows", ports=[_port(22), _port(443)])]
    events = diff_scans(prev, curr, network_id=NETWORK_ID)

    by_type = _by_type(events)
    assert len(by_type[ChangeEventType.OS_CHANGED]) == 1
    assert len(by_type[ChangeEventType.PORT_OPENED]) == 1
    assert len(by_type[ChangeEventType.PORT_CLOSED]) == 1
    opened = by_type[ChangeEventType.PORT_OPENED][0]
    closed = by_type[ChangeEventType.PORT_CLOSED][0]
    assert json.loads(opened.new_value)["port"] == 443
    assert json.loads(closed.old_value)["port"] == 80


def test_network_id_propagates_to_every_event() -> None:
    prev = [_snap(1, os_info="A", ports=[_port(22)])]
    curr = [_snap(1, os_info="B", ports=[_port(22), _port(80)]), _snap(2)]
    events = diff_scans(prev, curr, network_id=NETWORK_ID)

    assert len(events) >= 3  # HOST_APPEARED + PORT_OPENED + OS_CHANGED
    assert all(e.network_id == NETWORK_ID for e in events)


def test_port_without_state_is_treated_as_not_open() -> None:
    prev = [_snap(1, ports=[_port(22)])]
    curr = [_snap(1, ports=[{"port": 22, "protocol": "tcp"}])]
    events = diff_scans(prev, curr, network_id=NETWORK_ID)

    assert len(events) == 1
    assert events[0].event_type == ChangeEventType.PORT_CLOSED
