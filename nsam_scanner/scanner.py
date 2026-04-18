from __future__ import annotations

import logging
import shutil
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

NMAP_BINARY = "nmap"
DEFAULT_TIMEOUT_SEC = 600
DEFAULT_ARGS: tuple[str, ...] = (
    "-sS",
    "-sV",
    "-O",
    "-T4",
    "--host-timeout",
    "120s",
    "-oX",
    "-",
)
UNPRIVILEGED_ARGS: tuple[str, ...] = (
    "-sT",
    "-sV",
    "-T4",
    "--host-timeout",
    "120s",
    "-oX",
    "-",
)


class ScannerError(RuntimeError):
    pass


@dataclass
class ScannedHost:
    ip_address: str
    mac_address: str | None = None
    vendor: str | None = None
    hostname: str | None = None
    os_info: str | None = None
    status: str = "up"
    ports: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ip_address": self.ip_address,
            "mac_address": self.mac_address,
            "vendor": self.vendor,
            "hostname": self.hostname,
            "os_info": self.os_info,
            "status": self.status,
            "ports": self.ports,
        }


def _ensure_nmap_available() -> str:
    path = shutil.which(NMAP_BINARY)
    if path is None:
        raise ScannerError("nmap binary not found in PATH")
    return path


def _build_command(target: str, extra_args: list[str] | None, privileged: bool) -> list[str]:
    binary = _ensure_nmap_available()
    base = list(DEFAULT_ARGS if privileged else UNPRIVILEGED_ARGS)
    if extra_args:
        base.extend(extra_args)
    return [binary, *base, target]


def run_nmap_scan(
    target: str,
    *,
    extra_args: list[str] | None = None,
    privileged: bool = True,
    timeout: int = DEFAULT_TIMEOUT_SEC,
) -> str:
    """Run nmap against `target` and return XML output as a string."""
    cmd = _build_command(target, extra_args, privileged)
    logger.info("Running nmap: %s", " ".join(cmd))
    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ScannerError(f"nmap scan timed out after {timeout}s: {target}") from exc

    if completed.returncode != 0:
        stderr = (completed.stderr or "").strip()
        raise ScannerError(
            f"nmap exited with code {completed.returncode} for {target}: {stderr}"
        )

    return completed.stdout


def _parse_port(port_el: ET.Element) -> dict[str, Any] | None:
    state_el = port_el.find("state")
    if state_el is None:
        return None
    try:
        port_num = int(port_el.attrib["portid"])
    except (KeyError, ValueError):
        return None
    protocol = port_el.attrib.get("protocol", "tcp")
    state = state_el.attrib.get("state", "unknown")

    service_el = port_el.find("service")
    service_name: str | None = None
    version: str | None = None
    if service_el is not None:
        service_name = service_el.attrib.get("name")
        product = service_el.attrib.get("product")
        ver = service_el.attrib.get("version")
        extra = service_el.attrib.get("extrainfo")
        parts = [p for p in (product, ver, extra) if p]
        version = " ".join(parts) if parts else None

    entry: dict[str, Any] = {
        "port": port_num,
        "protocol": protocol,
        "service": service_name,
        "state": state,
    }
    if version:
        entry["version"] = version
    return entry


def _parse_host(host_el: ET.Element) -> ScannedHost | None:
    status_el = host_el.find("status")
    status = status_el.attrib.get("state", "unknown") if status_el is not None else "unknown"

    ip_address: str | None = None
    mac_address: str | None = None
    vendor: str | None = None
    for addr in host_el.findall("address"):
        addr_type = addr.attrib.get("addrtype")
        if addr_type in {"ipv4", "ipv6"} and ip_address is None:
            ip_address = addr.attrib.get("addr")
        elif addr_type == "mac":
            mac_address = addr.attrib.get("addr")
            vendor = addr.attrib.get("vendor") or vendor

    if ip_address is None:
        return None

    hostname: str | None = None
    hostnames_el = host_el.find("hostnames")
    if hostnames_el is not None:
        for hn in hostnames_el.findall("hostname"):
            name = hn.attrib.get("name")
            if name:
                hostname = name
                break

    os_info: str | None = None
    os_el = host_el.find("os")
    if os_el is not None:
        best: tuple[int, str] | None = None
        for match in os_el.findall("osmatch"):
            name = match.attrib.get("name")
            accuracy_raw = match.attrib.get("accuracy", "0")
            try:
                accuracy = int(accuracy_raw)
            except ValueError:
                accuracy = 0
            if name and (best is None or accuracy > best[0]):
                best = (accuracy, name)
        if best is not None:
            os_info = best[1]

    ports: list[dict[str, Any]] = []
    ports_el = host_el.find("ports")
    if ports_el is not None:
        for port_el in ports_el.findall("port"):
            parsed = _parse_port(port_el)
            if parsed is not None:
                ports.append(parsed)

    return ScannedHost(
        ip_address=ip_address,
        mac_address=mac_address,
        vendor=vendor,
        hostname=hostname,
        os_info=os_info,
        status=status,
        ports=ports,
    )


def parse_nmap_xml(xml_text: str) -> list[ScannedHost]:
    """Parse nmap XML output into structured host records."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ScannerError(f"failed to parse nmap XML: {exc}") from exc

    hosts: list[ScannedHost] = []
    for host_el in root.findall("host"):
        host = _parse_host(host_el)
        if host is not None:
            hosts.append(host)
    return hosts


def scan_target(
    target: str,
    *,
    extra_args: list[str] | None = None,
    privileged: bool = True,
    timeout: int = DEFAULT_TIMEOUT_SEC,
) -> list[ScannedHost]:
    """Run nmap against `target` and return parsed hosts."""
    xml_text = run_nmap_scan(
        target,
        extra_args=extra_args,
        privileged=privileged,
        timeout=timeout,
    )
    hosts = parse_nmap_xml(xml_text)
    logger.info("nmap scan finished: target=%s hosts_found=%d", target, len(hosts))
    return hosts
