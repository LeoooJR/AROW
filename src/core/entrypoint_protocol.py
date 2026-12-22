"""Protocols for core work appliers; keep work modules decoupled from ModelEntrypoint."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, TypeVar

if TYPE_CHECKING:
    from pathlib import Path

    from core.adb.client import AdbClient
    from core.adb.server import AdbServer
    from core.devices.phone import Phone
    from core.devices.reconciliation import PhoneIdentityChanged, PhoneMerged
    from core.signals import (
        CoreSignal,
        SimulationLocationValidatedPayload,
    )
    from core.simulation import Simulation

PayloadT = TypeVar("PayloadT")


class CoreSignalEmitter(Protocol):
    """Minimal entrypoint surface for main-thread core-bus emission."""

    def emit_core_signal(
        self: Self,
        signal: CoreSignal[PayloadT],
        payload: PayloadT,
    ) -> None:
        """Publish one typed payload on the core signal bus."""


class SimulationLookupEntrypoint(CoreSignalEmitter, Protocol):
    """Entrypoint surface for work that reads simulations after async completion."""

    def get_simulation(self: Self, simulation_id: str) -> Simulation | None:
        """Return the tracked simulation for an id, if it still exists."""


class SimulationMutationEntrypoint(SimulationLookupEntrypoint, Protocol):
    """Entrypoint surface for work that applies simulation state changes."""

    def set_simulation_spoofed_location(
        self: Self,
        simulation_id: str,
        lat: float,
        lon: float,
        marker: SimulationLocationValidatedPayload | None = None,
    ) -> None:
        """Apply and persist the simulation spoofed location."""

    def clear_rejected_simulation_marker(
        self: Self,
        simulation_id: str,
        *,
        lat: float,
        lon: float,
        position_m: int,
        line_code: str,
        line_troncon: int,
    ) -> None:
        """Clear and persist an exactly matching rejected marker."""

    def set_simulation_map_file(self: Self, simulation_id: str, map_file: Path) -> None:
        """Apply and persist a rendered map path."""

    def clear_simulation_map_file(self: Self, simulation_id: str) -> None:
        """Clear and persist a rendered map path."""


class PhoneReconciliationReportProtocol(Protocol):
    """Structural type for semantic phone-reconciliation reports."""

    @property
    def has_changes(self: Self) -> bool:
        """Return whether reconciliation produced any domain event."""

    @property
    def identity_changes(self: Self) -> tuple[PhoneIdentityChanged, ...]:
        """Return physical identity changes in event order."""

    @property
    def merges(self: Self) -> tuple[PhoneMerged, ...]:
        """Return absorbed phone identities and their canonical replacements."""


class AdbRuntimeEntrypoint(CoreSignalEmitter, Protocol):
    """Entrypoint surface for work that mutates ADB server/client handles."""

    adb_server: AdbServer | None
    adb_client: AdbClient | None


class StartupRuntimeEntrypoint(AdbRuntimeEntrypoint, Protocol):
    """Entrypoint surface for startup restoration and device activation."""

    def restore_persisted_simulation(self: Self, simulation: Simulation) -> None:
        """Register a simulation deserialized from disk."""

    def sync_last_active_device_id(self: Self, device_id: str | None) -> None:
        """Persist the last active handset id from startup metadata."""

    def create_simulation(self: Self, device_id: str) -> None:
        """Create or reuse the simulation bound to a paired device."""


class DeviceRegistrationEntrypoint(CoreSignalEmitter, Protocol):
    """Entrypoint surface for successful device pairing."""

    def register_paired_device(self: Self, phone: Phone) -> Phone:
        """Add or update a paired handset and return the canonical instance."""


class DeviceReconcileEntrypoint(CoreSignalEmitter, Protocol):
    """Entrypoint surface for refreshing known devices against paired state."""

    adb_server: AdbServer | None

    def reconcile_paired_devices(
        self: Self, phones: list[Phone]
    ) -> PhoneReconciliationReportProtocol:
        """Merge a fresh ADB discovery list into paired devices."""


class HostIdentityEntrypoint(CoreSignalEmitter, Protocol):
    """Entrypoint surface for persisted host install identity."""

    def set_host_identity(self: Self, stable_key: str) -> None:
        """Apply the stable host key derived from install identity."""
