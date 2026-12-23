"""Computer model, identity helper, and repository."""

from __future__ import annotations

import platform
from dataclasses import dataclass, field, replace
from typing import Optional, Self

from loguru import logger

from core.collection import Repository
from core.devices.base import Device, DeviceDescriptor
from core.network import is_non_loopback_ipv4, resolve_network_identity

_STABLE_PC_INSTALL_PREFIX = "pc:v1:install:"


def compute_computer_stable_key(install_token: str) -> str:
    """Return the persisted-install-based logical host identity."""
    token = (install_token or "").strip()
    return f"{_STABLE_PC_INSTALL_PREFIX}{token.casefold()}" if token else ""


@dataclass(frozen=True, match_args=True)
class ComputerDescriptor(DeviceDescriptor):
    """Metadata about the host computer."""

    __hash__ = None

    id: str = field(metadata={"description": "The id of the computer"}, default="")
    ip: str = field(
        metadata={"description": "The IP address of the computer"}, default=""
    )
    port: int | None = field(
        metadata={"description": "The computer communication port"}, default=None
    )

    state: Optional[str] = field(
        metadata={"description": "The state of the computer"},
        default=None,
        compare=False,
    )
    stable_key: str = field(
        metadata={"description": "Stable install-scoped host identity"},
        default="",
    )
    network_available: bool = field(
        metadata={
            "description": "Whether the host has a usable non-loopback IPv4 address"
        },
        default=False,
        compare=False,
    )

    def __str__(self: Self) -> str:
        """Format the host snapshot for diagnostics that show connection status."""
        return f"{self.id} - {self.name} - {self.os} - {self.ip}:{self.port} - {self.state} - {self.stable_key} - {self.network_available}"

    def __repr__(self: Self) -> str:
        """Preserve the host metadata needed to inspect a discovery snapshot."""
        return f"{self.__class__.__name__}(id={self.id}, name={self.name}, os={self.os}, ip={self.ip}, port={self.port}, state={self.state}, stable_key={self.stable_key!r}, network_available={self.network_available!r})"


class Computer(Device[ComputerDescriptor]):
    """Host computer device."""

    @property
    def id(self: Self) -> str:
        """Return the host identifier."""
        return self._descriptor.id

    @property
    def ip(self: Self) -> str:
        """Return the host IP address."""
        return self._descriptor.ip

    @property
    def port(self: Self) -> int | None:
        """Return the host communication port."""
        return self._descriptor.port

    def __init__(
        self: Self,
        id: str,
        name: str | None = None,
        os: str | None = None,
        ip: str | None = None,
        port: int | None = None,
        state: str | None = None,
    ) -> None:
        """Initialize the host computer and resolve missing local metadata.

        Args:
            id: Stable runtime identifier for the host.
            name: Host name, or ``None`` to use the platform node name.
            os: Operating-system name, or ``None`` to detect it.
            ip: Host IP address, or ``None`` to resolve the network identity.
            port: Optional host communication port.
            state: Optional host connection state.
        """
        resolved_name, resolved_os = name or platform.node(), os or platform.system()
        resolved_ip, network_available = (
            (ip, is_non_loopback_ipv4(ip))
            if ip is not None
            else self._resolve_network_identity()
        )
        descriptor = ComputerDescriptor(
            id=id,
            name=resolved_name,
            os=resolved_os.lower(),
            ip=resolved_ip,
            port=port,
            state=state,
            stable_key="",
            network_available=network_available,
        )
        super().__init__(descriptor=descriptor)

    @property
    def stable_key(self: Self) -> str:
        """Return the persisted install-scoped host identity."""
        return self._descriptor.stable_key

    @property
    def state(self: Self) -> str | None:
        """Return the current host state."""
        return self._descriptor.state

    @state.setter
    def state(self: Self, value: str | None) -> None:
        """Set the current host state."""
        self._descriptor = replace(self._descriptor, state=value)

    @property
    def network_available(self: Self) -> bool:
        """Return whether the host has a usable network identity."""
        return self._descriptor.network_available

    def set_stable_key(self: Self, stable_key: str) -> None:
        """Replace the persisted install-scoped host identity."""
        self._descriptor = replace(self._descriptor, stable_key=stable_key)

    def refresh_network_identity(self: Self) -> None:
        """Refresh the host IP address and network availability flag."""
        ip, network_available = self._resolve_network_identity()
        self._descriptor = replace(
            self._descriptor,
            ip=ip,
            network_available=network_available,
        )

    def _resolve_network_identity(self: Self) -> tuple[str, bool]:
        """Isolate host probes so tests can refresh host state without a network."""
        return resolve_network_identity()


class ComputerRepository(Repository[Computer]):
    """Repository that tracks the first added computer as its working device."""

    def __init__(self: Self) -> None:
        """Initialize an empty repository without a working computer."""
        super().__init__()
        self._working_device: Computer | None = None

    @property
    def working_device(self: Self) -> Computer | None:
        """Return the currently selected host computer."""
        return self.__dict__.get("_working_device", None)

    @working_device.setter
    def working_device(self: Self, device: Computer) -> None:
        """Select a host computer owned by this repository.

        Raises:
            ValueError: If ``device`` is not the stored instance for its id.
        """
        if device not in self:
            raise ValueError(f"Device with id {device.id} is not in the repository")
        self._working_device = device

    def add(self: Self, item: Computer) -> bool:
        """Add a computer and select the first successful addition.

        Args:
            item: Computer instance to own.

        Returns:
            ``True`` if inserted, or ``False`` for a logged duplicate rejection.
        """
        try:
            super().add(item)
        except ValueError as error:
            logger.error("Computer could not be added to repository", error=str(error))
            return False
        if self._working_device is None:
            self._working_device = item
        return True

    def remove(self: Self, item: Computer) -> bool:
        """Remove a computer and clear it when currently selected.

        Args:
            item: Exact canonical instance to remove.

        Returns:
            ``True`` if removed, or ``False`` if the exact instance is not owned.
        """
        try:
            super().remove(item)
        except ValueError as error:
            logger.error(
                "Computer could not be removed from repository", error=str(error)
            )
            return False
        if self._working_device is item:
            self._working_device = None
        return True
