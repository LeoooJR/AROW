from __future__ import annotations

import json
import shutil
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Final, Iterable, Self

from core.collection import Repository
from core.devices.phone import Phone
from core.devices.phone_repository import PhoneRepository
from core.devices.stable_key import FirstTierStableKey, StableKey
from core.geo.location import Location
from logger import logger

SIMULATION_REPOSITORY_SCHEMA_VERSION: Final[int] = 1  # JSON file schema version
MAX_SAVED_SIMULATIONS: Final[int] = 50
INDEX_FILENAME: Final[str] = (
    "index.json"  # File name of the index file; This file contains the list of all simulation IDs
)
SIMULATION_FILENAME: Final[str] = (
    "simulation.json"  # File name of the simulation file; This file contains the metadata of the simulation
)


@dataclass(unsafe_hash=True, match_args=True, frozen=False)
class Simulation:
    """Simulation."""

    id: Final[str] = field(
        default_factory=lambda: uuid.uuid4().hex,
        metadata={"description": "The id of the simulation"},
        hash=True,
    )
    real_location: Location = field(
        default_factory=lambda: Location(lat=0.0, lon=0.0, poi=None),
        metadata={"description": "The real location of the device"},
    )
    spoofed_location: Location = field(
        default_factory=lambda: Location(lat=0.0, lon=0.0, poi=None),
        metadata={"description": "The spoofed location to simulate on the device"},
    )
    device: Phone | None = field(
        default=None, metadata={"description": "The device of the simulation"}
    )
    map_file: Path | None = field(
        default=None, metadata={"description": "The map file of the simulation"}
    )
    log_file: Path | None = field(
        default=None, metadata={"description": "The log file of the simulation"}
    )
    active: bool = field(
        default=False, metadata={"description": "Whether the simulation is active"}
    )
    last_used_at_ns: int | None = field(
        default=None,
        compare=False,
        hash=False,
        metadata={"description": "Last use as Unix time in nanoseconds"},
    )
    # When True, ``__setattr__`` logs changes to the public simulation fields.
    _fields_ready: bool = field(init=False, repr=False, compare=False, default=False)

    def serialize(
        self: Self, simulation_dir: Path, *, json_compatible: bool = False
    ) -> dict[str, object]:
        """
        Convert the simulation to a payload.
        """
        return {
            "schema_version": SIMULATION_REPOSITORY_SCHEMA_VERSION,
            "id": self.id,
            "device": (
                self.device.serialize(json_compatible=json_compatible)
                if self.device is not None
                else None
            ),
            "real_location": self.real_location.serialize(),
            "spoofed_location": self.spoofed_location.serialize(),
            "map_file": _relative_to_simulation_dir(
                self.map_file, simulation_dir=simulation_dir
            ),
            "log_file": _relative_to_simulation_dir(
                self.log_file, simulation_dir=simulation_dir
            ),
            "active": self.active,
            "last_used_at_ns": self.last_used_at_ns,
        }

    @classmethod
    def deserialize(
        cls: type[Self], payload: dict[str, object], *, simulation_dir: Path
    ) -> Simulation:
        """
        Create a simulation from a persisted metadata payload.
        """
        schema_version = payload.get("schema_version")
        if schema_version != SIMULATION_REPOSITORY_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported simulation schema version: {schema_version!r}"
            )
        simulation_id = str(payload["id"])
        device_payload = payload.get("device")
        device: Phone | None = None
        if isinstance(device_payload, dict):
            device = Phone.deserialize(device_payload)
        real_location_payload = payload.get("real_location")
        spoofed_location_payload = payload.get("spoofed_location")
        if not isinstance(real_location_payload, dict):
            raise ValueError("Simulation payload missing real_location")
        if not isinstance(spoofed_location_payload, dict):
            raise ValueError("Simulation payload missing spoofed_location")
        map_file_raw = payload.get("map_file")
        log_file_raw = payload.get("log_file")
        map_file = _absolute_in_simulation_dir(
            None if map_file_raw is None else str(map_file_raw),
            simulation_dir=simulation_dir,
        )
        log_file = _absolute_in_simulation_dir(
            None if log_file_raw is None else str(log_file_raw),
            simulation_dir=simulation_dir,
        )
        active_raw = payload.get("active", False)
        active = active_raw if isinstance(active_raw, bool) else bool(active_raw)
        last_used = payload.get("last_used_at_ns")
        return cls(
            id=simulation_id,
            device=device,
            real_location=Location.deserialize(real_location_payload),
            spoofed_location=Location.deserialize(spoofed_location_payload),
            map_file=map_file,
            log_file=log_file,
            active=active,
            last_used_at_ns=last_used if type(last_used) is int else None,
        )

    def mark_used(self: Self) -> None:
        """Record use separately from writing metadata."""
        self.last_used_at_ns = time.time_ns()

    # Setting _fields_ready to True to allow __setattr__ to log changes to the public simulation fields
    # This is done in __post_init__ to avoid logging the initial values of the public simulation fields
    def __post_init__(self: Self) -> None:
        """Start tracking changes after dataclass construction initializes the saved fields."""
        object.__setattr__(self, "_fields_ready", True)

    # Overriding __setattr__ to log changes to the public simulation fields
    def __setattr__(self: Self, name: str, value: object) -> None:
        """Log meaningful field updates after construction to trace runtime state changes."""
        if name in self.__class__.__dataclass_fields__ and name != "_fields_ready":
            if self._fields_ready and hasattr(self, name):
                old = getattr(self, name)
                if old != value:
                    logger.debug(
                        "Simulation field updated",
                        simulation_id=self.id,
                        field=name,
                        old=old,
                        new=value,
                    )
        object.__setattr__(self, name, value)


@dataclass(frozen=True, slots=True)
class PersistedSimulationState:
    """Persisted simulation metadata loaded from disk for startup apply."""

    simulations: list[Simulation] = field(default_factory=list)
    last_active_device_id: str | None = None


def match_saved_phone(saved: Phone, devices: PhoneRepository) -> Phone | None:
    """Find the canonical phone using only its saved Tier-1 hardware identity."""
    identity = StableKey.from_value(saved.id)
    stable_key = StableKey.from_value(saved.stable_key)
    if isinstance(identity, FirstTierStableKey):
        if isinstance(stable_key, FirstTierStableKey) and identity != stable_key:
            return None
        stable_key = identity
    if not isinstance(stable_key, FirstTierStableKey):
        return None
    return devices.index_by_stable_identity().get(stable_key)


def _belongs_to_device(simulation: Simulation, device_id: str | None) -> bool:
    """Match a save by its physical owner's current or retained identity."""
    phone = simulation.device
    return (
        phone is not None
        and device_id is not None
        and (phone.id == device_id or any(c.id == device_id for c in phone.connections))
    )


def _relative_to_simulation_dir(path: Path | None, simulation_dir: Path) -> str | None:
    """
    Convert a path to a relative path to the simulation directory.
    """
    if path is None:
        return None
    try:
        return str(path.relative_to(simulation_dir))
    except ValueError:
        logger.warning(
            "Simulation artifact path is outside its simulation directory",
            path=str(path),
            simulation_dir=str(simulation_dir),
        )
        return str(path)


def _absolute_in_simulation_dir(
    path_value: str | None, simulation_dir: Path
) -> Path | None:
    """Resolve a persisted relative artifact path against a simulation directory."""
    if path_value is None:
        return None
    path = Path(path_value)
    if path.is_absolute():
        return path
    return simulation_dir / path


def _write_json_atomic(path: Path, payload: dict[str, object]) -> None:
    """
    Write a JSON file atomically.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(f"{path.suffix}.tmp")
    serialized = json.dumps(payload, indent=2)
    tmp_path.write_text(f"{serialized}\n", encoding="utf-8")
    tmp_path.replace(path)


class SimulationDiskStore:
    """Disk I/O for simulation metadata, index, and on-disk simulation directories."""

    def __init__(self: Self, save_dir: Path) -> None:
        """Initialize persistent storage in a simulation root directory.

        Args:
            save_dir: Root directory for the index and simulation folders.
        """
        self._save_dir: Path = save_dir
        self._index_simulation_ids: list[str] = []
        self._last_active_device_id: str | None = None
        self._save_dir.mkdir(parents=True, exist_ok=True)
        if not self.index_file.is_file():
            self.write_index([], None)
        else:
            self._load_index_from_disk()

    @property
    def save_dir(self: Self) -> Path:
        """Root directory for persisted simulation data."""
        return self._save_dir

    @property
    def index_file(self: Self) -> Path:
        """Path to the persisted simulation index file."""
        return self._save_dir / INDEX_FILENAME

    @property
    def last_active_device_id(self: Self) -> str | None:
        """Last active device id read from or written to the index."""
        return self._last_active_device_id

    def simulation_dir(self: Self, simulation_id: str) -> Path:
        """Directory for one simulation's on-disk artifacts."""
        return self._save_dir / simulation_id

    def simulation_metadata_file(self: Self, simulation_id: str) -> Path:
        """Path to one simulation's metadata JSON file."""
        return self.simulation_dir(simulation_id) / SIMULATION_FILENAME

    def _read_index_file(self: Self) -> dict[str, object] | None:
        """Read and parse the persisted index JSON file."""
        if not self.index_file.is_file():
            return None
        try:
            payload = json.loads(self.index_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            logger.warning(
                "Simulation index file could not be parsed",
                path=str(self.index_file),
                error=str(error),
            )
            return None
        if not isinstance(payload, dict):
            logger.warning(
                "Simulation index file is not a JSON object",
                path=str(self.index_file),
            )
            return None
        return payload

    def _parse_index_payload(
        self: Self, payload: dict[str, object]
    ) -> tuple[list[str], str | None] | None:
        """Extract simulation ids and last active device id from a parsed index payload."""
        schema_version = payload.get("schema_version")
        if schema_version != SIMULATION_REPOSITORY_SCHEMA_VERSION:
            logger.warning(
                "Simulation index uses an unsupported schema version",
                schema_version=schema_version,
            )
            return None
        simulation_ids_raw = payload.get("simulations", [])
        if not isinstance(simulation_ids_raw, list):
            logger.warning(
                "Simulation index entry is not a list",
                path=str(self.index_file),
            )
            return None
        simulation_ids = list(dict.fromkeys(str(item) for item in simulation_ids_raw))
        last_active_raw = payload.get("last_active_device_id")
        if last_active_raw is None:
            last_active_device_id: str | None = None
        else:
            last_active_device_id = str(last_active_raw).strip() or None
        return simulation_ids, last_active_device_id

    def _load_index_from_disk(self: Self) -> None:
        """Load index metadata and simulation ids from disk in a single read."""
        payload = self._read_index_file()
        if payload is None:
            return
        parsed = self._parse_index_payload(payload)
        if parsed is None:
            return
        self._index_simulation_ids, self._last_active_device_id = parsed

    def _load_simulation_from_disk(self: Self, simulation_id: str) -> Simulation | None:
        """Read one simulation metadata file from disk."""
        metadata_path = self.simulation_metadata_file(simulation_id)
        if not metadata_path.is_file():
            logger.warning(
                "Simulation metadata file is missing",
                simulation_id=simulation_id,
                path=str(metadata_path),
            )
            return None
        try:
            payload = json.loads(metadata_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            logger.warning(
                "Simulation metadata could not be parsed",
                simulation_id=simulation_id,
                path=str(metadata_path),
                error=str(error),
            )
            return None
        if not isinstance(payload, dict):
            logger.warning(
                "Simulation metadata is not a JSON object",
                simulation_id=simulation_id,
                path=str(metadata_path),
            )
            return None
        simulation_dir = self.simulation_dir(simulation_id)
        simulation = Simulation.deserialize(payload, simulation_dir=simulation_dir)
        if simulation.id != simulation_id:
            raise ValueError("Simulation metadata ID does not match the index")
        if simulation.last_used_at_ns is None:
            simulation.last_used_at_ns = metadata_path.stat().st_mtime_ns
        return simulation

    def _delete_persisted_simulation_dir(self: Self, simulation_id: str) -> None:
        """Delete a simulation directory from disk."""
        simulation_dir = self.simulation_dir(simulation_id)
        if simulation_dir.is_dir():
            self.delete_simulation_dir(simulation_id)
            logger.info(
                "Stale persisted simulation directory deleted",
                simulation_id=simulation_id,
                path=str(simulation_dir),
            )

    def load_for_devices(
        self: Self, devices: PhoneRepository
    ) -> PersistedSimulationState:
        """Load retained saves and bind those whose phones are present."""
        loaded: dict[str, Simulation] = {}
        for simulation_id in self._index_simulation_ids:
            simulation = self._load_indexed_simulation(simulation_id)
            if simulation is not None:
                loaded[simulation.id] = simulation
        last_active = self._last_active_device_id
        for simulation in self.evict_over_limit(loaded.values()):
            del loaded[simulation.id]
            if _belongs_to_device(simulation, device_id=last_active):
                last_active = None

        restored_last_active = None
        for simulation in loaded.values():
            saved = simulation.device
            if saved is None:
                raise RuntimeError(
                    "Loaded simulation lost its saved phone before rebinding"
                )
            was_last_active = _belongs_to_device(simulation, device_id=last_active)
            match = match_saved_phone(saved, devices=devices)
            phone = match if match is not None else saved
            simulation.device = phone
            if was_last_active or phone.id == last_active:
                restored_last_active = phone.id
        self.write_index(loaded, restored_last_active)
        return PersistedSimulationState(
            simulations=list(loaded.values()),
            last_active_device_id=restored_last_active,
        )

    def _load_indexed_simulation(self: Self, simulation_id: str) -> Simulation | None:
        """Load a reusable save and clear stale or invalid local records."""
        if not self._is_local_simulation_path(simulation_id):
            logger.warning(
                "Skipping invalid simulation path", simulation_id=simulation_id
            )
            return None
        try:
            simulation = self._load_simulation_from_disk(simulation_id)
        except (KeyError, TypeError, ValueError) as error:
            logger.warning(
                "Persisted simulation could not be deserialized",
                simulation_id=simulation_id,
                error=str(error),
            )
            simulation = None
        if simulation is None:
            self._delete_persisted_simulation_dir(simulation_id)
            return None
        if simulation.device is None:
            logger.warning(
                "Persisted simulation has no device",
                simulation_id=simulation_id,
            )
            self._delete_persisted_simulation_dir(simulation_id)
            return None
        return simulation

    def evict_over_limit(
        self: Self, simulations: Iterable[Simulation]
    ) -> Iterator[Simulation]:
        """Delete the oldest saves first and stop if a deletion fails."""
        oldest_first = sorted(
            simulations,
            key=lambda simulation: (simulation.last_used_at_ns or 0, simulation.id),
        )
        excess = len(oldest_first) - MAX_SAVED_SIMULATIONS
        for simulation in oldest_first[: max(0, excess)]:
            try:
                self.delete_simulation_dir(simulation.id)
            except OSError:
                logger.exception(
                    "Simulation eviction failed", simulation_id=simulation.id
                )
                return
            logger.info(
                "Least recently used simulation evicted", simulation_id=simulation.id
            )
            yield simulation

    def write_index(
        self: Self,
        simulation_ids: Iterable[str],
        last_active_device_id: str | None,
    ) -> Path:
        """Write the index file from explicit simulation ids and last active device id."""
        ids = list(simulation_ids)
        payload: dict[str, object] = {
            "schema_version": SIMULATION_REPOSITORY_SCHEMA_VERSION,
            "simulations": ids,
            "last_active_device_id": last_active_device_id,
        }
        _write_json_atomic(self.index_file, payload=payload)
        self._index_simulation_ids = ids
        self._last_active_device_id = last_active_device_id
        return self.index_file

    def write_simulation(self: Self, simulation: Simulation) -> Path:
        """Write one simulation metadata file."""
        simulation_dir = self.simulation_dir(simulation.id)
        simulation_dir.mkdir(parents=True, exist_ok=True)
        metadata_path = self.simulation_metadata_file(simulation.id)
        payload = simulation.serialize(simulation_dir, json_compatible=True)
        _write_json_atomic(metadata_path, payload=payload)
        return metadata_path

    def write_all(
        self: Self,
        simulations: Iterable[Simulation],
        last_active_device_id: str | None,
    ) -> None:
        """Write every simulation metadata file and the index."""
        for simulation in simulations:
            self.write_simulation(simulation)
        self.write_index(
            [simulation.id for simulation in simulations], last_active_device_id
        )

    def delete_simulation_dir(self: Self, simulation_id: str) -> None:
        """Remove a simulation directory from disk."""
        if not self._is_local_simulation_path(simulation_id):
            raise OSError("Simulation path is outside the save directory or is a link")
        simulation_dir = self.simulation_dir(simulation_id)
        try:
            shutil.rmtree(simulation_dir)
        except FileNotFoundError:
            if simulation_dir.exists():
                raise

    def _is_local_simulation_path(self: Self, simulation_id: str) -> bool:
        """Restrict persistence operations to the expected child of the save directory."""
        path = self.simulation_dir(simulation_id)
        return (
            path.parent == self._save_dir
            and path.name == simulation_id
            and simulation_id != ".."
            and not path.is_symlink()
            and not path.is_junction()
        )


class SimulationRepository(Repository[Simulation]):
    """In-memory repository for simulations; persistence delegated to SimulationDiskStore."""

    def __init__(self: Self, save_dir: Path) -> None:
        """Initialize an in-memory repository backed by disk storage.

        Args:
            save_dir: Root directory for persisted simulation state.
        """
        super().__init__()
        self._store = SimulationDiskStore(save_dir)
        self._last_active_device_id: str | None = self._store.last_active_device_id

    @property
    def last_active_device_id(self: Self) -> str | None:
        """Return the persisted last selected device id, if any."""
        return self._last_active_device_id

    @last_active_device_id.setter
    def last_active_device_id(self: Self, device_id: str | None) -> None:
        """Persist the last selected device id in the repository index."""
        normalized = (device_id or "").strip() or None
        self._last_active_device_id = normalized
        self.write_index()

    def sync_last_active_device_id(self: Self, device_id: str | None) -> None:
        """Update the in-memory last active device id without writing the index."""
        self._last_active_device_id = (device_id or "").strip() or None

    def restore(self: Self, simulation: Simulation) -> None:
        """Load a simulation into memory without creating new on-disk artifacts."""
        if simulation.id in self._repository:
            raise ValueError(f"Simulation with id {simulation.id} already exists")
        self._repository[simulation.id] = simulation
        logger.debug(
            "Simulation restored into repository",
            simulation_id=simulation.id,
            item_count=len(self._repository),
        )

    def load_all_for_devices(self: Self, devices: PhoneRepository) -> list[Simulation]:
        """Load retained simulations, including saves for unavailable phones."""
        state = self._store.load_for_devices(devices)
        for simulation in state.simulations:
            try:
                self.restore(simulation)
            except ValueError as error:
                logger.warning(
                    "Simulation could not be restored into repository",
                    simulation_id=simulation.id,
                    error=str(error),
                )
        self.sync_last_active_device_id(state.last_active_device_id)
        return list(state.simulations)

    @property
    def save_dir(self: Self) -> Path:
        """Get the save directory."""
        return self._store.save_dir

    @property
    def index_file(self: Self) -> Path:
        """Get the index file."""
        return self._store.index_file

    def simulation_dir(self: Self, simulation_id: str) -> Path:
        """Get the simulation directory."""
        return self._store.simulation_dir(simulation_id)

    def simulation_metadata_file(self: Self, simulation_id: str) -> Path:
        """Get the simulation metadata file."""
        return self._store.simulation_metadata_file(simulation_id)

    def write_index(self: Self) -> Path:
        """Write the index file from in-memory repository state."""
        return self._store.write_index(
            [simulation.id for simulation in self],
            self._last_active_device_id,
        )

    def write_simulation(self: Self, simulation: Simulation) -> Path:
        """Write the simulation metadata file."""
        return self._store.write_simulation(simulation)

    def write_all(self: Self) -> None:
        """Write all simulations and the index."""
        self._store.write_all(self, self._last_active_device_id)

    def evict_over_limit(self: Self) -> list[Simulation]:
        """Apply retention to the committed saves and update memory and index."""
        evicted: list[Simulation] = []
        for simulation in self._store.evict_over_limit(self):
            super().remove(simulation)
            if _belongs_to_device(simulation, device_id=self._last_active_device_id):
                self.sync_last_active_device_id(None)
            evicted.append(simulation)
        if evicted:
            try:
                self.write_index()
            except OSError:
                logger.exception("Simulation index could not be updated after eviction")
        return evicted

    def add(self: Self, item: Simulation) -> bool:
        """Add a simulation and persist its artifacts.

        Args:
            item: Simulation instance to own and persist.

        Returns:
            ``True`` after insertion and persistence complete.

        Raises:
            ValueError: If the identifier is already stored.
            OSError: If writing persisted artifacts fails.
        """
        if self.get(item.id) is not None:
            raise ValueError(f"Item with id {item.id} already exists")
        if item.last_used_at_ns is None:
            item.mark_used()
        simulation_dir = self.simulation_dir(item.id)
        try:
            simulation_dir.mkdir()
        except FileExistsError:
            if not simulation_dir.is_dir():
                raise
            created_directory = False
        else:
            created_directory = True
        try:
            item.log_file = simulation_dir / f"{item.id}.log"
            item.log_file.write_text(
                f"Simulation {item.id} created at {datetime.now().isoformat()}\n",
                encoding="utf-8",
            )
            self.write_simulation(item)
            self._store.write_index(
                [*self._repository, item.id], self._last_active_device_id
            )
        except OSError:
            if created_directory:
                try:
                    self._store.delete_simulation_dir(item.id)
                except OSError:
                    logger.exception(
                        "Incomplete simulation could not be removed",
                        simulation_id=item.id,
                    )
            raise
        super().add(item)
        return True

    def remove(self: Self, item: Simulation) -> bool:
        """Remove a simulation and delete its persisted directory.

        Args:
            item: Exact canonical simulation instance to remove.

        Returns:
            ``True`` after removal and persistence updates complete.

        Raises:
            ValueError: If the exact instance is not owned.
            OSError: If deleting artifacts or updating the index fails.
        """
        super().remove(item)
        self._store.delete_simulation_dir(item.id)
        self.write_index()
        return True
