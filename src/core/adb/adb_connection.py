"""Immutable observations of individual ADB endpoints."""

from __future__ import annotations

import datetime
import ipaddress
from dataclasses import dataclass
from typing import Literal, cast

ConnectivityType = Literal["usb", "wifi"]


def _connection_id_is_wifi(connection_id: str) -> bool:
    """Return whether an ADB id identifies a network connection.

    Args:
        connection_id: ADB endpoint identifier to classify.

    Returns:
        ``True`` for IPv4 endpoints and mDNS TLS service identifiers; otherwise
        ``False``. For example, ``192.168.1.20:5555`` returns ``True`` while
        ``emulator-5554`` and ``USB123456`` return ``False``.
    """
    normalized = connection_id.strip()
    if normalized.casefold().endswith("._adb-tls-connect._tcp"):
        return True
    if ":" not in normalized:
        return False
    host, port_value = normalized.rsplit(":", 1)
    try:
        ipaddress.IPv4Address(host)
        port = int(port_value)
    except (ipaddress.AddressValueError, ValueError):
        return False
    return 1 <= port <= 65535


def _resolve_connectivity_type(
    *,
    connection_id: str,
    ip: str | None,
    port: int | None,
    connectivity_type: ConnectivityType | None,
) -> ConnectivityType:
    """Resolve explicit or inferred ADB connectivity.

    Args:
        connection_id: ADB endpoint identifier used for fallback inference.
        ip: Optional endpoint IPv4 address.
        port: Optional endpoint TCP port.
        connectivity_type: Explicit transport type, when supplied by discovery.

    Returns:
        The explicit connectivity type, or an inferred ``"usb"``/``"wifi"``
        value.

    Raises:
        ValueError: If ``connectivity_type`` is neither ``"usb"`` nor
            ``"wifi"``.
    """
    if connectivity_type is not None:
        if connectivity_type not in ("usb", "wifi"):
            raise ValueError("connectivity_type must be 'usb' or 'wifi'")
        return connectivity_type
    if (ip or "").strip() and port is not None:
        return "wifi"
    return "wifi" if _connection_id_is_wifi(connection_id) else "usb"


@dataclass(frozen=True, slots=True)
class AdbConnection:
    """One immutable observation of an ADB endpoint.

    Attributes:
        id: Non-empty ADB endpoint identifier.
        state: Normalized ADB connection state.
        transport_id: ADB transport identifier from discovery.
        connectivity_type: Whether the endpoint uses USB or Wi-Fi.
        ip: Optional endpoint IPv4 address.
        port: Optional endpoint TCP port.
        last_connection: Latest time this endpoint was observed as active.
    """

    __hash__ = None  # type: ignore[assignment]

    id: str
    state: str = ""
    transport_id: str = ""
    connectivity_type: ConnectivityType = "usb"
    ip: str = ""
    port: int | None = None
    last_connection: datetime.datetime | None = None

    def __post_init__(self) -> None:
        """Normalize and validate the immutable connection snapshot.

        Raises:
            ValueError: If the endpoint id is blank, connectivity is invalid, or
                the port falls outside the valid TCP range.
            TypeError: If ``last_connection`` is not a datetime or ``None``.
        """
        connection_id = self.id.strip()
        if not connection_id:
            raise ValueError("ADB connection id must not be blank")
        if self.connectivity_type not in ("usb", "wifi"):
            raise ValueError("connectivity_type must be 'usb' or 'wifi'")
        if self.port is not None and (
            isinstance(self.port, bool) or not 1 <= self.port <= 65535
        ):
            raise ValueError("port must be between 1 and 65535")
        if self.last_connection is not None and not isinstance(
            self.last_connection, datetime.datetime
        ):
            raise TypeError("last_connection must be a datetime or None")
        object.__setattr__(self, "id", connection_id)
        object.__setattr__(self, "state", self.state.strip())
        object.__setattr__(self, "transport_id", self.transport_id.strip())
        object.__setattr__(self, "ip", self.ip.strip())

    @classmethod
    def observed(
        cls,
        id: str,
        *,
        state: str = "",
        transport_id: str = "",
        connectivity_type: ConnectivityType | None = None,
        ip: str | None = None,
        port: int | None = None,
        observed_at: datetime.datetime | None = None,
    ) -> AdbConnection:
        """Build a connection snapshot from one ADB observation.

        Args:
            id: ADB endpoint identifier.
            state: ADB state reported for the endpoint.
            transport_id: ADB transport identifier from discovery.
            connectivity_type: Explicit transport type, or ``None`` to infer it.
            ip: Optional endpoint IPv4 address.
            port: Optional endpoint TCP port.
            observed_at: Observation time used for an active endpoint. Defaults
                to the current local time.

        Returns:
            A normalized immutable connection snapshot. Inactive observations
            have no new ``last_connection`` timestamp.

        Raises:
            ValueError: If endpoint metadata violates connection invariants.
        """
        normalized_state = state.strip()
        last_connection = None
        if normalized_state.casefold() == "device":
            last_connection = observed_at or datetime.datetime.now()
        return cls(
            id=id,
            state=normalized_state,
            transport_id=transport_id,
            connectivity_type=_resolve_connectivity_type(
                connection_id=id,
                ip=ip,
                port=port,
                connectivity_type=connectivity_type,
            ),
            ip=ip or "",
            port=port,
            last_connection=last_connection,
        )

    @property
    def is_active(self) -> bool:
        """Return whether ADB reported the endpoint in the ``device`` state."""
        return self.state.casefold() == "device"

    def serialize(self, *, json_compatible: bool = False) -> dict[str, object]:
        """Serialize the connection snapshot.

        Args:
            json_compatible: Whether to encode the timestamp as ISO 8601 text.

        Returns:
            A payload containing all endpoint state.
        """
        return {
            "id": self.id,
            "state": self.state,
            "transport_id": self.transport_id,
            "connectivity_type": self.connectivity_type,
            "ip": self.ip,
            "port": self.port,
            "last_connection": (
                self.last_connection.isoformat()
                if json_compatible and self.last_connection is not None
                else self.last_connection
            ),
        }

    @classmethod
    def deserialize(cls, payload: dict[str, object]) -> AdbConnection:
        """Restore a connection snapshot from a serialized payload.

        Args:
            payload: Connection data containing at least an ``id`` field.

        Returns:
            The validated immutable connection snapshot.

        Raises:
            KeyError: If the required connection id is absent.
            ValueError: If a timestamp, port, or connection field is invalid.
            TypeError: If a parsed timestamp violates the connection contract.
        """
        raw_timestamp = payload.get("last_connection")
        timestamp = (
            datetime.datetime.fromisoformat(raw_timestamp)
            if isinstance(raw_timestamp, str) and raw_timestamp.strip()
            else raw_timestamp if isinstance(raw_timestamp, datetime.datetime) else None
        )
        raw_port = payload.get("port")
        port = (
            raw_port
            if isinstance(raw_port, int) and not isinstance(raw_port, bool)
            else (
                int(raw_port)
                if isinstance(raw_port, str) and raw_port.strip()
                else None
            )
        )
        return cls(
            id=str(payload["id"]),
            state=str(payload.get("state") or ""),
            transport_id=str(payload.get("transport_id") or ""),
            connectivity_type=cast(
                ConnectivityType, payload.get("connectivity_type") or "usb"
            ),
            ip=str(payload.get("ip") or ""),
            port=port,
            last_connection=timestamp,
        )
