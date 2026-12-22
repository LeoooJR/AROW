"""
Typed ADB stdout/stderr parsers.

When adding a parser:
1. Add a focused ``parse_*`` function.
2. Attach it to the command specification in ``core.adb.command``.
3. Capture representative output and add parser tests.
"""

from __future__ import annotations

import ipaddress
import re
from pathlib import Path
from typing import Final

from core.adb.adb_connection import AdbConnection
from core.adb.binary import AdbBinary
from core.adb.listing import AdbListedConnection
from core.devices.phone import Phone

_MAX_TCP_PORT: Final[int] = 65535

_PAIR_SUCCESS_LINE = re.compile(
    r"Successfully\s+paired\s+to\s+(\S+)\s+\[guid=([^\]]+)\]",
    re.IGNORECASE,
)

_SHELL_ENRICHMENT_KEY_MANUFACTURER: Final[str] = "manufacturer"
_SHELL_ENRICHMENT_KEY_MODEL: Final[str] = "model"
_SHELL_ENRICHMENT_KEY_DEVICE_NAME: Final[str] = "device_name"
_SHELL_ENRICHMENT_KEY_ANDROID_RELEASE: Final[str] = "android_release"
_SHELL_ENRICHMENT_KEY_SDK: Final[str] = "sdk"
_SHELL_ENRICHMENT_KEY_RO_SERIALNO: Final[str] = "ro_serialno"

ShellEnrichmentProperties = dict[str, str | int | None]


def parse_stripped_output(output: str) -> str:
    """Return stripped ADB output for simple scalar commands."""
    return output.strip()


def parse_pair(output: str) -> Phone | None:
    """
    Parse `adb pair` stdout/stderr into a ``Phone``.

    Success shape (one line): ``Successfully paired to host:port [guid=adb-…]``.
    Device id is the value after ``guid=`` (up to ``]``). Host/port use IPv4
    ``host:port`` parsing via a final ``:`` split.
    """
    for raw in output.splitlines():
        if match := _PAIR_SUCCESS_LINE.search(raw.strip()):
            phone = _phone_from_pair_match(match)
            if phone is not None:
                return phone
    return None


def _phone_from_pair_match(match: re.Match[str]) -> Phone | None:
    """Build a phone only when ADB supplies a device ID and a valid port."""
    hostport, device_id = match.group(1), match.group(2).strip()
    if not device_id or ":" not in hostport:
        return None
    host, port_text = hostport.rsplit(":", 1)
    port = parse_optional_int_line(port_text)
    if port is None or not 1 <= port <= _MAX_TCP_PORT:
        return None
    return Phone(
        AdbConnection.observed(device_id, ip=host, port=port, state="device"),
        name=None,
    )


def parse_mdns_check(output: str) -> bool:
    """Return True when `adb mdns check` reports a running mDNS daemon."""
    return "mdns daemon version" in output.casefold()


def parse_binary_version(output: str) -> AdbBinary:
    """Parse `adb --version` output into bundled binary metadata."""
    version = ""
    build_version: str | None = None
    build_number: int | None = None
    installed_path: Path | None = None
    for raw in output.splitlines():
        line = raw.strip()
        if line:
            if not version:
                version = line
            elif line.startswith("Version "):
                build_version = line.removeprefix("Version ").strip() or None
                if build_version is not None:
                    suffix = build_version.rsplit("-", 1)[-1]
                    build_number = parse_optional_int_line(suffix)
            elif line.startswith("Installed as "):
                installed_path = Path(line.removeprefix("Installed as ").strip())
    return AdbBinary(
        path=installed_path or AdbBinary().path,
        version=version,
        build_number=build_number,
        build_version=build_version,
    )


def parse_devices(output: str) -> list[AdbListedConnection]:
    """Parse ``adb devices -l`` into endpoint rows; skip malformed lines."""
    observations: list[AdbListedConnection] = []
    for line in output.splitlines():
        observation = _parse_device_row(line)
        if observation is not None:
            observations.append(observation)
    return observations


def _parse_device_row(line: str) -> AdbListedConnection | None:
    """Exclude headers and incomplete endpoints from the discovery result."""
    if line.strip().startswith("List of devices attached"):
        return None
    tokens = line.split()
    if len(tokens) < 6:
        return None
    connection_id, state = tokens[:2]
    metadata = dict(token.split(":", 1) for token in tokens[2:] if ":" in token)
    try:
        product = metadata["product"]
        model = metadata["model"]
        device = metadata["device"]
        transport_id = metadata["transport_id"]
        ip = ""
        port: int | None = None
        if ":" in connection_id:
            host, port_text = connection_id.rsplit(":", 1)
            ipaddress.IPv4Address(host)
            parsed_port = int(port_text)
            if 1 <= parsed_port <= _MAX_TCP_PORT:
                ip, port = host, parsed_port
        connection = AdbConnection.observed(
            connection_id, ip=ip, port=port, state=state, transport_id=transport_id
        )
        return AdbListedConnection(
            connection=connection, product=product, model=model, device=device
        )
    except (KeyError, ValueError, TypeError):
        return None


def parse_device_state_from_listing(output: str, device_id: str) -> str | None:
    """Return the state from an exact ``adb devices -l`` row match."""
    for raw_line in output.splitlines():
        tokens = raw_line.strip().split()
        if len(tokens) >= 2 and tokens[0] == device_id:
            return tokens[1]
    return None


def parse_optional_int_line(output: str) -> int | None:
    """Parse a lone integer line; return ``None`` for empty or invalid output."""
    text = output.strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def parse_shell_enrichment_properties(output: str) -> ShellEnrichmentProperties:
    """Parse batch shell enrichment output as one ``key=value`` per line."""
    parsed: ShellEnrichmentProperties = {
        _SHELL_ENRICHMENT_KEY_MANUFACTURER: "",
        _SHELL_ENRICHMENT_KEY_MODEL: "",
        _SHELL_ENRICHMENT_KEY_DEVICE_NAME: "",
        _SHELL_ENRICHMENT_KEY_ANDROID_RELEASE: "",
        _SHELL_ENRICHMENT_KEY_SDK: None,
        _SHELL_ENRICHMENT_KEY_RO_SERIALNO: "",
    }
    valid_keys = frozenset(parsed)
    for line in output.splitlines():
        raw_key, separator, value = line.partition("=")
        key = raw_key.strip()
        if separator and key in valid_keys:
            if key == _SHELL_ENRICHMENT_KEY_SDK:
                parsed[key] = parse_optional_int_line(value)
            else:
                parsed[key] = value.strip()
    return parsed


def parse_battery(output: str) -> dict[str, int | bool | str]:
    """Parse the key/value body from ``adb shell dumpsys battery``."""
    parsed: dict[str, int | bool | str] = {}
    in_section = False
    for raw_line in output.splitlines():
        if "Current Battery Service state:" in raw_line:
            in_section = True
        elif in_section:
            if parsed and not raw_line.strip():
                return parsed
            if raw_line.strip() and (
                match := re.match(r"^\s+(.+?):\s*(.+)$", raw_line)
            ):
                key = _normalize_kv_key(match.group(1))
                parsed[key] = _coerce_dumpsys_scalar(match.group(2))
    return parsed


def _normalize_kv_key(key: str) -> str:
    """Make dumpsys field names usable as stable dictionary keys."""
    return key.strip().lower().replace(" ", "_").replace("/", "_")


def _coerce_dumpsys_scalar(text: str) -> int | bool | str:
    """Preserve native scalar types where the dumpsys value is unambiguous."""
    stripped = text.strip()
    lowered = stripped.lower()
    if lowered in ("true", "false"):
        return lowered == "true"
    try:
        return int(stripped)
    except ValueError:
        return stripped


def parse_window_summary(output: str) -> dict[str, str | bool | None]:
    """Extract the small window-manager summary consumed by the application."""
    summary: dict[str, str | bool | None] = {}
    match = re.search(r"mAwake=(true|false)", output)
    if match:
        summary["m_awake"] = match.group(1) == "true"
    match = re.search(r"mScreenOnFully=(true|false)", output)
    if match:
        summary["m_screen_on_fully"] = match.group(1) == "true"
    match = re.search(r"screenState=(\S+)", output)
    if match:
        summary["screen_state"] = match.group(1)
    match = re.search(r"Display\{#[0-9]+\s+state=\w+\s+size=([0-9]+x[0-9]+)", output)
    if match:
        summary["display_size"] = match.group(1)
    match = re.search(r"mFocusedApp=(.+)$", output, re.MULTILINE)
    if match:
        summary["m_focused_app"] = match.group(1).strip()
    match = re.search(r"mCurrentFocus=(.+)$", output, re.MULTILINE)
    if match:
        summary["m_current_focus"] = match.group(1).strip()
    return summary


def parse_notification_post(output: str) -> bool:
    """True when `cmd notification post` echoed a posting confirmation."""
    return "posting:" in output.lower()
