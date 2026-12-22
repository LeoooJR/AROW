"""Preflight decorator for core runtime work ``run()`` methods."""

from __future__ import annotations

import functools
from typing import Callable, Never, TypeGuard, TypeVar

from logger import logger

TOutcome = TypeVar("TOutcome")
TWork = TypeVar("TWork")

PreflightErrorFactory = Callable[[object], BaseException]

_SERVER_ATTRS = ("_adb_server", "adb_server")
_CLIENT_ATTRS = ("_adb_client", "adb_client")
_DEVICE_IP_ATTRS = ("_ip", "ip")
_DEVICE_PORT_ATTRS = ("_port", "port")


def _resolve_attr(work: object, names: tuple[str, ...]) -> object | None:
    """Support the attribute aliases carried by different runtime work objects."""
    for name in names:
        if hasattr(work, name):
            value = getattr(work, name)
            if value is not None:
                return value
    return None


def _resolve_server(work: object) -> object | None:
    """Find the server attached to the work item before probing its health."""
    return _resolve_attr(work, names=_SERVER_ATTRS)


def _resolve_client(work: object) -> object | None:
    """Find the client attached to the work item before checking shell readiness."""
    return _resolve_attr(work, names=_CLIENT_ATTRS)


def _valid_device_port(value: object) -> TypeGuard[int]:
    """Reject boolean and out-of-range values before comparing actual endpoints."""
    return (
        not isinstance(value, bool) and isinstance(value, int) and 1 <= value <= 65535
    )


def _resolve_device_endpoint(work: object) -> tuple[str, int] | None:
    """Require a usable host and port before checking whether a device is paired."""
    ip = _resolve_attr(work, names=_DEVICE_IP_ATTRS)
    port = _resolve_attr(work, names=_DEVICE_PORT_ATTRS)
    if not isinstance(ip, str) or not ip.strip():
        return None
    if not _valid_device_port(port):
        return None
    return ip, port


def _device_endpoint_status(work: object, server: object) -> bool | None:
    """Return duplicate status, or ``None`` when the check cannot be performed."""
    endpoint = _resolve_device_endpoint(work)
    paired_devices = getattr(server, "paired_devices", None)
    if endpoint is None or paired_devices is None:
        return None
    try:
        devices = iter(paired_devices)
    except TypeError:
        return None
    ip, port = endpoint
    for device in devices:
        connections = getattr(device, "connections", ())
        for connection in connections:
            device_port = getattr(connection, "port", None)
            if (
                getattr(connection, "ip", None) == ip
                and _valid_device_port(device_port)
                and device_port == port
            ):
                return True
    return False


def device_endpoint_is_paired(work: object) -> bool:
    """Return whether work targets an endpoint already present on its ADB server."""
    server = _resolve_server(work)
    return server is not None and _device_endpoint_status(work, server=server) is True


def _validate_client_usable(client: object) -> bool:
    """Validate that the client has binary metadata required for ADB execution."""
    binary = getattr(client, "binary", None)
    if binary is None:
        return False
    path = getattr(binary, "path", None)
    return path is not None and str(path).strip() != ""


def _server_is_running(server: object) -> bool:
    """Check live server readiness when work requests an ADB health probe."""
    probe = getattr(server, "is_server_running", None)
    if not callable(probe):
        return False
    return bool(probe())


def _server_mdns_available(server: object) -> bool:
    """Refresh mDNS readiness just before work that needs wireless discovery."""
    refresh = getattr(server, "refresh_mdns_availability", None)
    if not callable(refresh):
        return False
    return bool(refresh())


def _server_network_available(server: object) -> bool:
    """Refresh host-network availability at the point where work depends on it."""
    refresh = getattr(server, "refresh_network_availability", None)
    if not callable(refresh):
        return False
    return bool(refresh())


def _raise_preflight_error(
    work: object,
    error_to_raise: BaseException | PreflightErrorFactory | None,
) -> Never:
    """Map a failed prerequisite to the exception contract for this work item."""
    if error_to_raise is None:
        raise RuntimeError("Core runtime work preflight failed")
    if callable(error_to_raise):
        raise error_to_raise(work)
    raise error_to_raise


def preflight(
    *,
    check_server_started: bool = False,
    check_client_created: bool = False,
    check_device_not_paired: bool = False,
    check_network_available: bool = False,
    check_mdns_available: bool = False,
    error_to_raise: BaseException | PreflightErrorFactory | None = None,
) -> Callable[[Callable[[TWork], TOutcome]], Callable[[TWork], TOutcome]]:
    """
    Run active ADB preflight checks before a work ``run()`` body.

    Entrypoint callers may still perform cheap property guards; this decorator
    performs runtime health probes once the work instance holds server/client refs.
    """

    def decorator(
        run_method: Callable[[TWork], TOutcome],
    ) -> Callable[[TWork], TOutcome]:
        """Attach the configured prerequisites to a parameterless work method."""

        @functools.wraps(run_method)
        def wrapper(self: TWork) -> TOutcome:
            """Stop work before its first side effect when a required ADB service is unavailable."""
            server: object | None = None

            if (
                check_server_started
                or check_device_not_paired
                or check_network_available
                or check_mdns_available
            ):
                server = _resolve_server(self)
                if server is None:
                    logger.warning(
                        "Work preflight failed because the ADB server is missing",
                        work_type=type(self).__name__,
                    )
                    _raise_preflight_error(self, error_to_raise=error_to_raise)

            if check_device_not_paired and server is not None:
                endpoint_status = _device_endpoint_status(self, server=server)
                if endpoint_status is None:
                    logger.warning(
                        "Work preflight failed because device endpoint metadata is unavailable",
                        work_type=type(self).__name__,
                    )
                    _raise_preflight_error(self, error_to_raise=error_to_raise)
                if endpoint_status:
                    logger.warning(
                        "Work preflight failed because the device endpoint is already paired",
                        work_type=type(self).__name__,
                    )
                    _raise_preflight_error(self, error_to_raise=error_to_raise)

            if check_server_started and server is not None:
                if not _server_is_running(server):
                    logger.warning(
                        "Work preflight failed because the ADB server is unhealthy",
                        work_type=type(self).__name__,
                    )
                    _raise_preflight_error(self, error_to_raise=error_to_raise)

            if check_client_created:
                client = _resolve_client(self)
                if client is None or not _validate_client_usable(client):
                    logger.warning(
                        "Work preflight failed because the ADB client is unavailable",
                        work_type=type(self).__name__,
                    )
                    _raise_preflight_error(self, error_to_raise=error_to_raise)

            if check_network_available and server is not None:
                if not _server_network_available(server):
                    logger.warning(
                        "Work preflight failed because the host network is unavailable",
                        work_type=type(self).__name__,
                    )
                    _raise_preflight_error(self, error_to_raise=error_to_raise)

            if check_mdns_available and server is not None:
                if not _server_mdns_available(server):
                    logger.warning(
                        "Work preflight failed because ADB mDNS is unavailable",
                        work_type=type(self).__name__,
                    )
                    _raise_preflight_error(self, error_to_raise=error_to_raise)

            return run_method(self)

        return wrapper

    return decorator
