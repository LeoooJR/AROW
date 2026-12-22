"""Simulation lifecycle operations owned by the core model entrypoint."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Literal, Self

from arow_contract.domain import (
    GeographicCoordinates,
    Milestone,
    MilestoneId,
    RailwaySectionId,
)

from core.devices.phone import Phone
from core.geo.location import Location
from core.signals import (
    ActiveDeviceUnavailablePayload,
    CoreSignals,
    SimulationCreatedPayload,
    SimulationCreationFailedPayload,
    SimulationDeletedPayload,
    SimulationDeleteSkippedPayload,
    SimulationLocationValidatedPayload,
    SimulationLocationValidationRequestedPayload,
    SimulationMapFileChangedPayload,
    SimulationPositionChangedPayload,
    SimulationRestoredPayload,
    SimulationStateChangedPayload,
)
from core.simulation import Simulation, SimulationRepository, match_saved_phone
from logger import logger

if TYPE_CHECKING:
    from core.adb.client import AdbClient
    from core.adb.server import AdbServer
    from core.entrypoint import ModelEntrypoint


class SimulationService:
    """Own simulation CRUD, location setters, and related core signal emission."""

    def __init__(self: Self, entrypoint: ModelEntrypoint, *, save_dir: Path) -> None:
        """Initialize simulation operations for a model entrypoint.

        Args:
            entrypoint: Model entrypoint used for state and signal access.
            save_dir: Root directory for persisted simulations.
        """
        self._entrypoint = entrypoint
        self._simulations = SimulationRepository(save_dir)

    @property
    def _adb_server(self: Self) -> AdbServer | None:
        """Read the current server so startup and shutdown do not leave a stale reference."""
        return self._entrypoint.adb_server

    @property
    def _adb_client(self: Self) -> AdbClient | None:
        """Read the current client before accepting a new simulation request."""
        return self._entrypoint.adb_client

    def restore_persisted_simulation(self: Self, simulation: Simulation) -> None:
        """
        Restore one persisted simulation into the in-memory repository.

        Disk deserialization validates milestone/railway data synchronously via
        ``Location.deserialize``; async map revalidation is requested later when
        the restored simulation is selected through ``create_simulation``.
        """
        try:
            self._simulations.restore(simulation)
        except ValueError as error:
            logger.warning(
                "Persisted simulation could not be restored",
                simulation_id=simulation.id,
                error=str(error),
            )

    def sync_last_active_device_id(self: Self, device_id: str | None) -> None:
        """Update the in-memory last-active device id without writing the index."""
        self._simulations.sync_last_active_device_id(device_id)

    def on_device_unavailable(self: Self, device_id: str) -> None:
        """Clear the visible selection while retaining the last selected save."""
        if self._simulations.last_active_device_id == device_id:
            self._entrypoint.emit_core_signal(
                CoreSignals.ACTIVE_DEVICE_UNAVAILABLE,
                ActiveDeviceUnavailablePayload(device_id=device_id),
            )

    def rebind_phone_identity(self: Self, old_phone_id: str, new_phone_id: str) -> None:
        """Persist a physical identity promotion for simulations using that phone."""
        last_active_rebound = self._simulations.last_active_device_id == old_phone_id
        if last_active_rebound:
            self._simulations.sync_last_active_device_id(new_phone_id)
        simulation_rebound = any(
            simulation.device is not None
            and simulation.device.identity.value == new_phone_id
            for simulation in self._simulations
        )
        if simulation_rebound:
            self._simulations.write_all()
        elif last_active_rebound:
            self._simulations.write_index()

    def validate_phone_merge(
        self: Self, survivor: Phone, absorbed: tuple[Phone, ...]
    ) -> None:
        """Reject consolidation of phones with competing simulation histories.

        Args:
            survivor: Canonical phone proposed to survive the merge.
            absorbed: Other canonical phones proposed for absorption.

        Raises:
            ValueError: If more than one owner has a linked simulation.
        """
        owners = (survivor, *absorbed)
        linked = [
            simulation
            for simulation in self._simulations
            if any(simulation.device is phone for phone in owners)
        ]
        if len(linked) > 1:
            raise ValueError("phone merge conflicts with multiple linked simulations")

    def rebind_merged_phone(self: Self, absorbed_id: str, survivor: Phone) -> None:
        """Preserve one absorbed phone's simulation under its new owner.

        Args:
            absorbed_id: Previous physical identity of the absorbed owner.
            survivor: Canonical phone retained after consolidation.
        """
        simulation = self._get_simulation_for_device(absorbed_id)
        last_active_rebound = self._simulations.last_active_device_id == absorbed_id
        if last_active_rebound:
            self._simulations.sync_last_active_device_id(survivor.id)
        if simulation is not None:
            simulation.device = survivor
            self._simulations.write_all()
        elif last_active_rebound:
            self._simulations.write_index()

    def create_simulation(self: Self, device_id: str) -> None:
        """
        Create a new simulation or restore an existing one for a paired device.

        Emits ``SIMULATION_CREATED``, ``SIMULATION_RESTORED``, or
        ``SIMULATION_CREATION_FAILED``.
        """
        server = self._adb_server
        if server is None or self._adb_client is None:
            self._emit_simulation_creation_failed(
                device_id,
                device=None,
                reason="ADB server must be initialized before creating a simulation",
            )
            return
        device = server.paired_devices.get(device_id)
        if device is None:
            self._emit_simulation_creation_failed(
                device_id,
                device=None,
                reason=f"Device with id {device_id} not found",
            )
            return
        try:
            simulation = self._find_saved_simulation(device)
            if simulation is None:
                simulation = Simulation(device=device)
                self._simulations.add(simulation)
                self._evict_old_saves()
                server.set_working_device(device)
                self._simulations.last_active_device_id = device_id
                logger.info(
                    "Simulation created",
                    simulation_id=simulation.id,
                    device_id=device.identity.value,
                    device_name=device.name,
                )
                self._entrypoint.emit_core_signal(
                    CoreSignals.SIMULATION_CREATED,
                    SimulationCreatedPayload(
                        simulation_id=simulation.id,
                        device_id=device.identity.value,
                        device_name=device.name,
                    ),
                )
            else:
                simulation.device = device
                self._persist_simulation_best_effort(simulation, record_use=True)
                server.set_working_device(device)
                self._simulations.last_active_device_id = device_id
                self._emit_simulation_restored(simulation, device)
        except (OSError, ValueError) as error:
            self._emit_simulation_creation_failed(
                device_id,
                device=device,
                reason=str(error),
            )

    def _find_saved_simulation(self: Self, device: Phone) -> Simulation | None:
        """Reuse the live owner or match a retained save by hardware identity."""
        server = self._adb_server
        if server is None:
            raise RuntimeError(
                "ADB server must be initialized before matching saved simulations"
            )
        candidates: list[tuple[bool, int, str, Simulation]] = []
        for simulation in self._simulations:
            owner = simulation.device
            if owner is not None:
                already_bound = owner is device
                if (
                    already_bound
                    or match_saved_phone(owner, devices=server.paired_devices) is device
                ):
                    candidates.append(
                        (
                            not already_bound,
                            -(simulation.last_used_at_ns or 0),
                            simulation.id,
                            simulation,
                        )
                    )
        return min(candidates)[3] if candidates else None

    def _emit_simulation_restored(
        self: Self, simulation: Simulation, device: Phone
    ) -> None:
        """
        Emit restore signals and request async marker revalidation when needed.

        Persisted simulations are validated synchronously during
        ``Simulation.deserialize`` (referentiel lookup on disk load). When a
        restored simulation already has a spoofed milestone, we still emit
        ``SIMULATION_LOCATION_VALIDATION_REQUESTED`` so map/UI consumers refresh
        through the canonical async validation path on the main-thread bus.
        """
        logger.info(
            "Simulation restored",
            simulation_id=simulation.id,
            device_id=device.identity.value,
        )
        self._entrypoint.emit_core_signal(
            CoreSignals.SIMULATION_RESTORED,
            SimulationRestoredPayload(
                simulation_id=simulation.id,
                device_id=device.identity.value,
                device_name=device.name,
            ),
        )
        if simulation.spoofed_location.poi is None:
            return
        poi = simulation.spoofed_location.poi
        self._entrypoint.emit_core_signal(
            CoreSignals.SIMULATION_LOCATION_VALIDATION_REQUESTED,
            SimulationLocationValidationRequestedPayload(
                simulation_id=simulation.id,
                position_m=poi.position_meters,
                line_code=poi.line_code,
                line_troncon=poi.section_rank,
                lat=poi.coordinates.latitude,
                lon=poi.coordinates.longitude,
            ),
        )

    def _emit_simulation_creation_failed(
        self: Self,
        device_id: str,
        *,
        device: Phone | None,
        reason: str,
    ) -> None:
        """Publish a typed simulation creation failure for controller bridging."""
        device_name = device.name if device is not None else device_id
        logger.error(
            "Simulation creation failed",
            device_id=device_id,
            device_name=device_name,
            reason=reason,
        )
        self._entrypoint.emit_core_signal(
            CoreSignals.SIMULATION_CREATION_FAILED,
            SimulationCreationFailedPayload(
                device_id=device_id,
                device_name=device_name,
                reason=reason,
            ),
        )

    def get_simulation(self: Self, simulation_id: str) -> Simulation | None:
        """Get a simulation by id."""
        return self._simulations.get(simulation_id)

    def is_simulation_active(self: Self, simulation_id: str) -> bool:
        """Check if a simulation is active."""
        simulation = self._simulations.get(simulation_id)
        if simulation is None:
            raise ValueError(f"Simulation with id {simulation_id} not found")
        return simulation.active

    def set_simulation_active(self: Self, simulation_id: str, *, active: bool) -> None:
        """Set a simulation active or inactive."""
        simulation = self._simulations.get(simulation_id)
        if simulation is None:
            raise ValueError(f"Simulation with id {simulation_id} not found")
        if simulation.active == active:
            return
        simulation.active = active
        self._persist_simulation_best_effort(simulation, record_use=True)
        self._entrypoint.emit_core_signal(
            CoreSignals.SIMULATION_STATE_CHANGED,
            SimulationStateChangedPayload(
                simulation_id=simulation.id,
                active=simulation.active,
            ),
        )

    def set_simulation_real_location(
        self: Self, simulation_id: str, lat: float, lon: float
    ) -> None:
        """Set the simulation real device location and emit position changed."""
        simulation = self._simulations.get(simulation_id)
        if simulation is None:
            raise ValueError(f"Simulation with id {simulation_id} not found")
        self._set_simulation_location(
            simulation,
            "real_location",
            Location(lat=lat, lon=lon, poi=None),
        )

    def set_simulation_spoofed_location(
        self: Self,
        simulation_id: str,
        lat: float,
        lon: float,
        marker: SimulationLocationValidatedPayload | None = None,
    ) -> None:
        """Set spoofed location; rebuild validated milestone from payload when provided."""
        simulation = self._simulations.get(simulation_id)
        if simulation is None:
            raise ValueError(f"Simulation with id {simulation_id} not found")
        poi: Milestone | None = None
        if marker is not None:
            poi = Milestone(
                MilestoneId(
                    RailwaySectionId(marker.line_code, marker.line_troncon),
                    marker.position_m,
                ),
                GeographicCoordinates(marker.lat, marker.lon),
                marker.label,
            )
            lat, lon = poi.coordinates.latitude, poi.coordinates.longitude
        self._set_simulation_location(
            simulation,
            "spoofed_location",
            Location(lat=lat, lon=lon, poi=poi),
        )

    def set_simulation_map_file(self: Self, simulation_id: str, map_file: Path) -> None:
        """Set the simulation map file path and emit map-file changed."""
        simulation = self._simulations.get(simulation_id)
        if simulation is None:
            raise ValueError(f"Simulation with id {simulation_id} not found")
        if simulation.map_file == map_file:
            return
        simulation.map_file = map_file
        self._persist_simulation_best_effort(simulation)
        self._entrypoint.emit_core_signal(
            CoreSignals.SIMULATION_MAP_FILE_CHANGED,
            SimulationMapFileChangedPayload(
                simulation_id=simulation.id,
                map_file_path=map_file,
            ),
        )

    def clear_simulation_map_file(self: Self, simulation_id: str) -> None:
        """Clear and persist the map path after a render failure."""
        simulation = self._simulations.get(simulation_id)
        if simulation is None:
            raise ValueError(f"Simulation with id {simulation_id} not found")
        if simulation.map_file is None:
            return
        simulation.map_file = None
        self._persist_simulation_best_effort(simulation)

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
        """Clear a persisted marker only when the rejection matches it exactly."""
        simulation = self._simulations.get(simulation_id)
        if simulation is None:
            raise ValueError(f"Simulation with id {simulation_id} not found")
        current_location = simulation.spoofed_location
        current_poi = current_location.poi
        if current_poi is None:
            return
        if current_location.lat != lat or current_location.lon != lon:
            return
        if current_poi.position_meters != position_m:
            return
        if current_poi.line_code != line_code:
            return
        if current_poi.section_rank != line_troncon:
            return
        logger.debug(
            "Rejected persisted simulation location cleared",
            simulation_id=simulation_id,
            position_m=position_m,
            line_code=line_code,
            line_troncon=line_troncon,
        )
        self._set_simulation_location(
            simulation,
            "spoofed_location",
            Location(lat=lat, lon=lon, poi=None),
            record_use=False,
        )

    def _set_simulation_location(
        self: Self,
        simulation: Simulation,
        field_name: Literal["real_location", "spoofed_location"],
        location: Location,
        *,
        record_use: bool = True,
    ) -> None:
        """Assign a location field when changed and emit position changed."""
        current = getattr(simulation, field_name)
        if current == location:
            return
        setattr(simulation, field_name, location)
        self._persist_simulation_best_effort(simulation, record_use=record_use)
        self._entrypoint.emit_core_signal(
            CoreSignals.SIMULATION_POSITION_CHANGED,
            SimulationPositionChangedPayload(simulation_id=simulation.id),
        )

    def _persist_simulation_best_effort(
        self: Self, simulation: Simulation, *, record_use: bool = False
    ) -> None:
        """Persist a mutation without changing existing runtime failure semantics."""
        try:
            if record_use:
                simulation.mark_used()
            self._simulations.write_simulation(simulation)
        except Exception:
            logger.exception(
                "Simulation persistence failed after state mutation",
                simulation_id=simulation.id,
            )

    def delete_simulation(self: Self, simulation: Simulation) -> None:
        """Delete a simulation from the in-memory repository."""
        self._simulations.remove(simulation)

    def persist_simulations(self: Self) -> None:
        """Persist every simulation and the repository index to disk."""
        # A forced close can run before startup has loaded the saved index.
        # Creates and deletes already persist their index changes immediately.
        if self._simulations:
            self._simulations.write_all()

    def _evict_old_saves(self: Self) -> None:
        """Apply retention and publish removals so the view can drop evicted entries."""
        for simulation in self._simulations.evict_over_limit():
            self._entrypoint.emit_core_signal(
                CoreSignals.SIMULATION_EVICTED,
                SimulationDeletedPayload(simulation_id=simulation.id),
            )

    def _get_simulation_for_device(self: Self, device_id: str) -> Simulation | None:
        """Return the existing simulation for a device when one is already tracked."""
        for simulation in self._simulations:
            device = simulation.device
            if device is not None and device.identity.value == device_id:
                return simulation
        return None

    def delete_simulation_for_device(self: Self, device_id: str) -> None:
        """Delete a simulation for a device and emit deleted/skipped signals."""
        server = self._adb_server
        device = server.paired_devices.get(device_id) if server is not None else None
        simulation = (
            self._find_saved_simulation(device)
            if device is not None
            else self._get_simulation_for_device(device_id)
        )
        if simulation is None:
            logger.debug(
                "Simulation deletion skipped because no device simulation was found",
                device_id=device_id,
            )
            self._entrypoint.emit_core_signal(
                CoreSignals.SIMULATION_DELETE_SKIPPED,
                SimulationDeleteSkippedPayload(
                    device_id=device_id,
                    reason=f"Simulation for device with id {device_id} not found",
                ),
            )
            return
        simulation_id = simulation.id
        self.delete_simulation(simulation)
        logger.info(
            "Simulation deleted",
            simulation_id=simulation_id,
            device_id=device_id,
        )
        self._entrypoint.emit_core_signal(
            CoreSignals.SIMULATION_DELETED,
            SimulationDeletedPayload(
                simulation_id=simulation_id,
                device_id=device_id,
            ),
        )
        if self._adb_server is not None:
            working_device = self._adb_server.get_working_device()
            if (
                working_device is not None
                and working_device.identity.value == device_id
            ):
                self._adb_server.clear_working_device()
        if self._simulations.last_active_device_id == device_id:
            self._simulations.last_active_device_id = None
