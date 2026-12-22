"""Tests for SimulationRepository JSON persistence."""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from pathlib import Path

import pytest

from core import simulation as simulation_module
from core.devices.phone import Phone
from core.devices.phone_repository import PhoneRepository
from core.geo.location import Location
from core.simulation import (
    INDEX_FILENAME,
    SIMULATION_FILENAME,
    SIMULATION_REPOSITORY_SCHEMA_VERSION,
    Simulation,
    SimulationDiskStore,
    SimulationRepository,
)
from core.tests.phone_test_factory import make_phone


def test_init_writes_empty_index(tmp_path: Path) -> None:
    repository = SimulationRepository(tmp_path / "simulations")

    index_path = repository.index_file
    assert index_path.is_file()
    payload = json.loads(index_path.read_text(encoding="utf-8"))
    assert payload == {
        "schema_version": SIMULATION_REPOSITORY_SCHEMA_VERSION,
        "simulations": [],
        "last_active_device_id": None,
    }


def test_init_loads_last_active_device_id_from_index(tmp_path: Path) -> None:
    save_dir = tmp_path / "simulations"
    save_dir.mkdir(parents=True)
    index_path = save_dir / INDEX_FILENAME
    payload = {
        "schema_version": SIMULATION_REPOSITORY_SCHEMA_VERSION,
        "simulations": [],
        "last_active_device_id": "device-1",
    }
    index_path.write_text(f"{json.dumps(payload)}\n", encoding="utf-8")

    repository = SimulationRepository(save_dir)

    assert repository.last_active_device_id == "device-1"


def test_set_last_active_device_id_persists_to_index(tmp_path: Path) -> None:
    repository = SimulationRepository(tmp_path / "simulations")

    repository.last_active_device_id = "device-1"

    payload = json.loads(repository.index_file.read_text(encoding="utf-8"))
    assert payload["last_active_device_id"] == "device-1"
    assert repository.last_active_device_id == "device-1"


def test_load_all_for_devices_clears_last_active_when_device_missing(
    tmp_path: Path,
) -> None:
    repository = SimulationRepository(tmp_path / "simulations")
    repository.last_active_device_id = "missing-device"

    loaded_repository = SimulationRepository(tmp_path / "simulations")
    loaded_repository.load_all_for_devices(PhoneRepository())

    assert loaded_repository.last_active_device_id is None
    index_payload = json.loads(loaded_repository.index_file.read_text(encoding="utf-8"))
    assert index_payload["last_active_device_id"] is None


def test_init_preserves_existing_index(tmp_path: Path) -> None:
    save_dir = tmp_path / "simulations"
    save_dir.mkdir(parents=True)
    index_path = save_dir / INDEX_FILENAME
    payload = {
        "schema_version": SIMULATION_REPOSITORY_SCHEMA_VERSION,
        "simulations": ["sim-1"],
    }
    index_path.write_text(f"{json.dumps(payload)}\n", encoding="utf-8")

    repository = SimulationRepository(save_dir)

    payload = json.loads(index_path.read_text(encoding="utf-8"))
    assert payload == {
        "schema_version": SIMULATION_REPOSITORY_SCHEMA_VERSION,
        "simulations": ["sim-1"],
    }
    assert repository.last_active_device_id is None


def test_add_updates_index_and_writes_metadata(tmp_path: Path) -> None:
    repository = SimulationRepository(tmp_path / "simulations")
    simulation = Simulation(id="sim-1")
    repository.add(simulation)

    payload = json.loads(repository.index_file.read_text(encoding="utf-8"))
    assert payload == {
        "schema_version": SIMULATION_REPOSITORY_SCHEMA_VERSION,
        "simulations": ["sim-1"],
        "last_active_device_id": None,
    }
    assert repository.simulation_metadata_file("sim-1").is_file()


def test_add_only_survives_reload_without_write_all(tmp_path: Path) -> None:
    repository = SimulationRepository(tmp_path / "simulations")
    paired_phone = make_phone(
        id="device-1", name="Pixel", state="device", hardware_serial="SER-123"
    )
    simulation = Simulation(id="sim-1", device=paired_phone, active=False)
    repository.add(simulation)

    paired_devices = PhoneRepository()
    paired_devices.add(paired_phone)
    state = SimulationDiskStore(tmp_path / "simulations").load_for_devices(
        paired_devices
    )

    assert len(state.simulations) == 1
    assert state.simulations[0].id == "sim-1"
    assert state.simulations[0].device is paired_phone


def test_phone_from_payload_rebuilds_persisted_fields() -> None:
    phone = make_phone(
        id="device-1", name="Pixel", state="device", ip="10.0.0.5", port=5555
    )
    payload = phone.serialize(json_compatible=False)
    restored = Phone.deserialize(payload)

    assert restored.id == phone.id
    assert restored.name == phone.name
    assert restored.os == phone.os
    assert restored.connections == phone.connections
    assert restored.stable_key == phone.stable_key


def test_simulation_from_payload_rebuilds_fields(tmp_path: Path) -> None:
    device = make_phone(id="device-1", name="Pixel", state="device")
    simulation_dir = tmp_path / "sim-1"
    map_file = simulation_dir / "map" / "sim-1.html"
    log_file = simulation_dir / "sim-1.log"
    map_file.parent.mkdir(parents=True, exist_ok=True)
    map_file.write_text("<html></html>", encoding="utf-8")
    log_file.write_text("log", encoding="utf-8")
    simulation = Simulation(
        id="sim-1",
        device=device,
        real_location=Location(lat=1.0, lon=2.0, poi=None),
        spoofed_location=Location(lat=3.0, lon=4.0, poi=None),
        map_file=map_file,
        log_file=log_file,
        active=True,
    )
    payload = simulation.serialize(simulation_dir, json_compatible=True)
    restored = Simulation.deserialize(payload, simulation_dir=simulation_dir)

    assert restored.id == "sim-1"
    assert restored.device is not None
    assert restored.device.id == "device-1"
    assert restored.real_location == simulation.real_location
    assert restored.spoofed_location == simulation.spoofed_location
    assert restored.map_file == map_file
    assert restored.log_file == log_file
    assert restored.active is True
    assert restored.device.connections == device.connections


def test_simulation_deserialize_ignores_legacy_device_timestamp(tmp_path: Path) -> None:
    device = make_phone(id="device-1", name="Pixel", state="device")
    simulation = Simulation(id="sim-1", device=device)
    simulation_dir = tmp_path / "sim-1"
    payload = simulation.serialize(simulation_dir, json_compatible=True)
    device_payload = payload["device"]
    assert isinstance(device_payload, dict)
    device_payload.pop("connections")
    device_payload.pop("preferred_connection_id")
    device_payload["id"] = "device-1"
    device_payload["state"] = "offline"
    device_payload["last_communication"] = "2025-06-15T10:30:00"

    restored = Simulation.deserialize(payload, simulation_dir=simulation_dir)

    assert restored.device is not None
    assert restored.device.connections[0].id == "device-1"
    assert restored.device.connections[0].last_connection is None


def test_simulation_payload_round_trips_external_artifact_paths(
    tmp_path: Path,
) -> None:
    simulation_dir = tmp_path / "sim-1"
    external_dir = tmp_path / "external"
    external_dir.mkdir(parents=True)
    map_file = external_dir / "sim-1.html"
    log_file = external_dir / "sim-1.log"
    map_file.write_text("<html></html>", encoding="utf-8")
    log_file.write_text("log", encoding="utf-8")
    simulation = Simulation(
        id="sim-1",
        map_file=map_file,
        log_file=log_file,
    )

    payload = simulation.serialize(simulation_dir, json_compatible=True)
    restored = Simulation.deserialize(payload, simulation_dir=simulation_dir)

    assert payload["map_file"] == str(map_file)
    assert payload["log_file"] == str(log_file)
    assert restored.map_file == map_file
    assert restored.log_file == log_file


def test_disk_store_load_for_devices_binds_paired_phone(tmp_path: Path) -> None:
    repository = SimulationRepository(tmp_path / "simulations")
    paired_phone = make_phone(
        id="device-1", name="Pixel", state="device", hardware_serial="SER-123"
    )
    simulation = Simulation(id="sim-1", device=paired_phone, active=False)
    repository.add(simulation)
    repository.write_all()

    paired_devices = PhoneRepository()
    paired_devices.add(paired_phone)
    state = SimulationDiskStore(tmp_path / "simulations").load_for_devices(
        paired_devices
    )

    assert len(state.simulations) == 1
    assert state.simulations[0].device is paired_phone
    assert state.last_active_device_id is None


def test_load_all_for_devices_binds_existing_phone_instance(tmp_path: Path) -> None:
    repository = SimulationRepository(tmp_path / "simulations")
    paired_phone = make_phone(
        id="device-1", name="Pixel", state="device", hardware_serial="SER-123"
    )
    simulation = Simulation(
        id="sim-1",
        device=paired_phone,
        active=False,
    )
    repository.add(simulation)
    repository.write_all()

    loaded_repository = SimulationRepository(tmp_path / "simulations")
    paired_devices = PhoneRepository()
    paired_devices.add(paired_phone)
    loaded = loaded_repository.load_all_for_devices(paired_devices)

    assert len(loaded) == 1
    assert loaded[0].device is paired_phone
    assert loaded_repository.get("sim-1") is loaded[0]


def test_load_all_for_devices_rebinds_simulation_by_stable_key_when_adb_id_changes(
    tmp_path: Path,
) -> None:
    repository = SimulationRepository(tmp_path / "simulations")
    persisted_phone = make_phone(
        id="device-old",
        name="Pixel",
        state="device",
        hardware_serial="SER-123",
    )
    legacy_phone = persisted_phone.serialize(json_compatible=True)
    legacy_phone["id"] = "legacy-phone-id"
    persisted_phone = Phone.deserialize(legacy_phone)
    simulation = Simulation(id="sim-1", device=persisted_phone, active=True)
    repository.add(simulation)
    repository.last_active_device_id = persisted_phone.id
    repository.write_all()

    rebound_phone = make_phone(
        id="device-new",
        name="Pixel",
        state="device",
        hardware_serial="SER-123",
    )
    paired_devices = PhoneRepository()
    paired_devices.add(make_phone("device-old", hardware_serial="SER-OTHER"))
    paired_devices.add(rebound_phone)

    loaded_repository = SimulationRepository(tmp_path / "simulations")
    loaded = loaded_repository.load_all_for_devices(paired_devices)

    assert len(loaded) == 1
    assert loaded[0].device is rebound_phone
    assert loaded_repository.last_active_device_id == rebound_phone.id
    index_payload = json.loads(loaded_repository.index_file.read_text(encoding="utf-8"))
    assert index_payload["last_active_device_id"] == rebound_phone.id
    assert loaded_repository.simulation_dir("sim-1").exists()


def test_load_all_for_devices_does_not_rebind_by_collision_prone_stable_key(
    tmp_path: Path,
) -> None:
    repository = SimulationRepository(tmp_path / "simulations")
    persisted_phone = make_phone(
        id="device-old",
        name="Pixel",
        state="device",
        product="pixel",
        model="Pixel 8",
        manufacturer="Google",
    )
    persisted_phone.hardware_serial = ""
    assert persisted_phone.stable_key.startswith("fp:v1:")
    simulation = Simulation(id="sim-1", device=persisted_phone, active=True)
    repository.add(simulation)
    repository.last_active_device_id = persisted_phone.id
    repository.write_all()

    rebound_phone = make_phone(
        id="device-new",
        name="Pixel",
        state="device",
        product="pixel",
        model="Pixel 8",
        manufacturer="Google",
    )
    rebound_phone.hardware_serial = ""
    assert rebound_phone.stable_key == persisted_phone.stable_key
    paired_devices = PhoneRepository()
    paired_devices.add(rebound_phone)

    loaded_repository = SimulationRepository(tmp_path / "simulations")
    loaded = loaded_repository.load_all_for_devices(paired_devices)

    (retained,) = loaded
    assert retained.device is not None
    assert retained.device.id == persisted_phone.id
    assert loaded_repository.last_active_device_id == persisted_phone.id
    assert loaded_repository.simulation_dir("sim-1").exists()
    index_payload = json.loads(loaded_repository.index_file.read_text(encoding="utf-8"))
    assert index_payload["simulations"] == ["sim-1"]
    assert index_payload["last_active_device_id"] == persisted_phone.id


def test_load_all_for_devices_retains_absent_phone_through_shutdown(
    tmp_path: Path,
) -> None:
    repository = SimulationRepository(tmp_path / "simulations")
    stale_device = make_phone(id="missing-device", name="Ghost", state="device")
    simulation = Simulation(id="sim-stale", device=stale_device)
    repository.add(simulation)
    repository.write_all()

    loaded_repository = SimulationRepository(tmp_path / "simulations")
    loaded = loaded_repository.load_all_for_devices(PhoneRepository())

    assert [item.id for item in loaded] == ["sim-stale"]
    loaded_repository.write_all()
    assert loaded_repository.simulation_dir("sim-stale").exists()
    index_payload = json.loads(loaded_repository.index_file.read_text(encoding="utf-8"))
    assert index_payload["simulations"] == ["sim-stale"]


def test_startup_evicts_legacy_saves_using_metadata_mtime_and_id(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(simulation_module, "MAX_SAVED_SIMULATIONS", 1)
    phone = make_phone("absent", state="device")
    store = SimulationDiskStore(tmp_path)
    store.write_all(
        [Simulation(id=id, device=phone) for id in ("b", "a", "older")], phone.id
    )
    newest_mtime = 3_000_000_000
    for id, mtime in (
        ("a", newest_mtime),
        ("b", newest_mtime),
        ("older", 1_000_000_000),
    ):
        file = store.simulation_metadata_file(id)
        payload = json.loads(file.read_text(encoding="utf-8"))
        del payload["last_used_at_ns"]
        file.write_text(json.dumps(payload), encoding="utf-8")
        os.utime(file, ns=(mtime, mtime))
    unindexed = tmp_path / "unindexed"
    unindexed.mkdir()

    repository = SimulationRepository(tmp_path)
    (retained,) = repository.load_all_for_devices(PhoneRepository())
    repository.write_all()

    assert retained.id == "b"
    assert retained.last_used_at_ns == newest_mtime
    assert not (tmp_path / "a").exists()
    assert not (tmp_path / "older").exists()
    assert unindexed.exists()
    payload = json.loads(
        store.simulation_metadata_file("b").read_text(encoding="utf-8")
    )
    assert payload["last_used_at_ns"] == newest_mtime


def test_eviction_failure_leaves_newer_saves_and_retries_oldest(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(simulation_module, "MAX_SAVED_SIMULATIONS", 2)
    repository = SimulationRepository(tmp_path)
    for index in range(3):
        repository.add(
            Simulation(
                id=f"sim-{index}",
                device=make_phone(f"phone-{index}"),
                last_used_at_ns=index,
            )
        )
    repository.last_active_device_id = "phone-0"

    def deny_deletion(self: SimulationDiskStore, simulation_id: str) -> None:
        assert simulation_id == "sim-0"
        raise PermissionError("locked")

    with monkeypatch.context() as mocked:
        mocked.setattr(SimulationDiskStore, "delete_simulation_dir", deny_deletion)
        assert repository.evict_over_limit() == []
    assert len(repository) == 3
    assert all(repository.simulation_dir(f"sim-{n}").exists() for n in range(3))

    assert [simulation.id for simulation in repository.evict_over_limit()] == ["sim-0"]
    assert repository.last_active_device_id is None
    assert not repository.simulation_dir("sim-0").exists()
    assert json.loads(repository.index_file.read_text(encoding="utf-8"))[
        "simulations"
    ] == ["sim-1", "sim-2"]


def test_failed_new_save_keeps_committed_simulations_and_index(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(simulation_module, "MAX_SAVED_SIMULATIONS", 1)
    repository = SimulationRepository(tmp_path)
    existing = Simulation(id="existing", device=make_phone("phone"))
    repository.add(existing)
    committed_index = repository.index_file.read_bytes()

    def fail_index(
        store: SimulationDiskStore,
        simulation_ids: Iterable[str],
        last_active_device_id: str | None,
    ) -> Path:
        """Simulate a locked index after a candidate save starts writing."""
        raise PermissionError("locked")

    monkeypatch.setattr(SimulationDiskStore, "write_index", fail_index)
    with pytest.raises(PermissionError, match="locked"):
        repository.add(Simulation(id="failed", device=make_phone("new-phone")))

    assert list(repository) == [existing]
    assert repository.evict_over_limit() == []
    assert repository.index_file.read_bytes() == committed_index
    assert repository.simulation_metadata_file(existing.id).is_file()
    assert not repository.simulation_dir("failed").exists()


def test_load_all_for_devices_deletes_invalid_persisted_simulation(
    tmp_path: Path,
) -> None:
    save_dir = tmp_path / "simulations"
    repository = SimulationRepository(save_dir)
    paired_phone = make_phone(id="device-1", name="Pixel", state="device")
    simulation = Simulation(id="sim-1", device=paired_phone)
    repository.add(simulation)
    repository.write_all()
    metadata_path = repository.simulation_metadata_file("sim-1")
    payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    payload["schema_version"] = 999
    metadata_path.write_text(f"{json.dumps(payload)}\n", encoding="utf-8")

    loaded_repository = SimulationRepository(save_dir)
    paired_devices = PhoneRepository()
    paired_devices.add(paired_phone)

    loaded = loaded_repository.load_all_for_devices(paired_devices)

    assert loaded == []
    assert not loaded_repository.simulation_dir("sim-1").exists()
    index_payload = json.loads(loaded_repository.index_file.read_text(encoding="utf-8"))
    assert index_payload["simulations"] == []


def test_load_all_for_devices_deletes_simulation_with_missing_location_payload(
    tmp_path: Path,
) -> None:
    save_dir = tmp_path / "simulations"
    repository = SimulationRepository(save_dir)
    paired_phone = make_phone(id="device-1", name="Pixel", state="device")
    simulation = Simulation(id="sim-1", device=paired_phone)
    repository.add(simulation)
    repository.write_all()
    metadata_path = repository.simulation_metadata_file("sim-1")
    payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    payload.pop("real_location")
    metadata_path.write_text(f"{json.dumps(payload)}\n", encoding="utf-8")

    loaded_repository = SimulationRepository(save_dir)
    paired_devices = PhoneRepository()
    paired_devices.add(paired_phone)

    loaded = loaded_repository.load_all_for_devices(paired_devices)

    assert loaded == []
    assert not loaded_repository.simulation_dir("sim-1").exists()
    index_payload = json.loads(loaded_repository.index_file.read_text(encoding="utf-8"))
    assert index_payload["simulations"] == []


def test_load_all_for_devices_deletes_simulation_without_persisted_device(
    tmp_path: Path,
) -> None:
    save_dir = tmp_path / "simulations"
    repository = SimulationRepository(save_dir)
    paired_phone = make_phone(id="device-1", name="Pixel", state="device")
    simulation = Simulation(id="sim-1", device=paired_phone)
    repository.add(simulation)
    repository.write_all()
    metadata_path = repository.simulation_metadata_file("sim-1")
    payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    payload["device"] = None
    metadata_path.write_text(f"{json.dumps(payload)}\n", encoding="utf-8")

    loaded_repository = SimulationRepository(save_dir)
    paired_devices = PhoneRepository()
    paired_devices.add(paired_phone)

    loaded = loaded_repository.load_all_for_devices(paired_devices)

    assert loaded == []
    assert not loaded_repository.simulation_dir("sim-1").exists()
    index_payload = json.loads(loaded_repository.index_file.read_text(encoding="utf-8"))
    assert index_payload["simulations"] == []


def test_write_all_writes_simulation_json_and_index_last(tmp_path: Path) -> None:
    repository = SimulationRepository(tmp_path / "simulations")
    device = make_phone(id="device-1", name="Pixel", state="device")
    simulation_one = Simulation(
        id="sim-1",
        device=device,
        real_location=Location(lat=1.0, lon=2.0, poi=None),
        spoofed_location=Location(lat=3.0, lon=4.0, poi=None),
        active=True,
    )
    simulation_two = Simulation(id="sim-2")
    repository.add(simulation_one)
    repository.add(simulation_two)

    simulation_dir = repository.simulation_dir("sim-1")
    map_file = simulation_dir / "map" / "sim-1.html"
    map_file.parent.mkdir(parents=True, exist_ok=True)
    map_file.write_text("<html></html>", encoding="utf-8")
    simulation_one.map_file = map_file

    repository.write_all()

    simulation_payload = json.loads(
        repository.simulation_metadata_file("sim-1").read_text(encoding="utf-8")
    )
    assert simulation_payload == {
        "schema_version": SIMULATION_REPOSITORY_SCHEMA_VERSION,
        "id": "sim-1",
        "device": device.serialize(json_compatible=True),
        "real_location": {"lat": 1.0, "lon": 2.0, "poi": None},
        "spoofed_location": {"lat": 3.0, "lon": 4.0, "poi": None},
        "map_file": "map/sim-1.html",
        "log_file": "sim-1.log",
        "active": True,
        "last_used_at_ns": simulation_one.last_used_at_ns,
    }

    index_payload = json.loads(repository.index_file.read_text(encoding="utf-8"))
    assert index_payload == {
        "schema_version": SIMULATION_REPOSITORY_SCHEMA_VERSION,
        "simulations": ["sim-1", "sim-2"],
        "last_active_device_id": None,
    }
    assert repository.simulation_metadata_file("sim-2").is_file()


def test_remove_updates_index(tmp_path: Path) -> None:
    repository = SimulationRepository(tmp_path / "simulations")
    simulation = Simulation(id="sim-1")
    assert repository.add(simulation) is True
    assert repository.simulation_metadata_file(simulation.id).is_file()
    assert repository.remove(simulation) is True
    assert not repository.simulation_dir(simulation.id).exists()

    payload = json.loads(repository.index_file.read_text(encoding="utf-8"))
    assert payload == {
        "schema_version": SIMULATION_REPOSITORY_SCHEMA_VERSION,
        "simulations": [],
        "last_active_device_id": None,
    }


def test_remove_rejects_same_id_clone_without_deleting_persisted_state(
    tmp_path: Path,
) -> None:
    repository = SimulationRepository(tmp_path / "simulations")
    stored = Simulation(id="sim-1")
    repository.add(stored)
    simulation_dir = repository.simulation_dir(stored.id)

    with pytest.raises(ValueError, match="not the stored repository instance"):
        repository.remove(Simulation(id="sim-1"))

    assert repository.get("sim-1") is stored
    assert simulation_dir.is_dir()
    assert repository.simulation_metadata_file("sim-1").is_file()
    index_payload = json.loads(repository.index_file.read_text(encoding="utf-8"))
    assert index_payload["simulations"] == ["sim-1"]


@pytest.mark.parametrize(
    ("filename", "relative_path"),
    [
        (INDEX_FILENAME, INDEX_FILENAME),
        (SIMULATION_FILENAME, f"sim-1/{SIMULATION_FILENAME}"),
    ],
)
def test_json_files_use_atomic_suffix_pattern(
    tmp_path: Path, filename: str, relative_path: str
) -> None:
    repository = SimulationRepository(tmp_path / "simulations")
    if filename == SIMULATION_FILENAME:
        simulation = Simulation(id="sim-1")
        repository.add(simulation)

    target = repository.save_dir / relative_path
    assert target.is_file()
    assert not target.with_suffix(f"{target.suffix}.tmp").exists()
