"""Tests for ModelEntrypoint.reconcile_paired_devices."""

from __future__ import annotations

import datetime
import json
from pathlib import Path

import pytest

from application_paths import ApplicationPaths
from core.adb.adb_connection import AdbConnection
from core.adb.adb_mock import MockAdbClient, MockAdbServer, MockAdbState
from core.adb.listing import AdbListedConnection
from core.devices.phone import Phone
from core.devices.reconciliation import (
    PhoneAdded,
    PhoneIdentityChanged,
    PhoneMerged,
    PhoneRemoved,
    PhoneUpdated,
)
from core.entrypoint import ModelEntrypoint
from core.signals import (
    CoreSignals,
    SimulationCreatedPayload,
    SimulationRestoredPayload,
)
from core.simulation import Simulation
from core.tests.signal_test_helpers import seed_adb_startup_for_entrypoint
from core.work.render_map_work import RenderMapOutcome

pytestmark = [pytest.mark.devices]

_OBSERVED_AT = datetime.datetime(2026, 1, 1, 12, 0)


def _phone(
    connection_id: str,
    *,
    state: str = "device",
    model: str = "",
    hardware_serial: str = "",
    connectivity_type: str | None = None,
) -> Phone:
    return Phone(
        AdbConnection.observed(
            connection_id,
            state=state,
            connectivity_type=connectivity_type,  # type: ignore[arg-type]
            observed_at=_OBSERVED_AT,
        ),
        model=model,
        hardware_serial=hardware_serial,
    )


def _create_simulation_id(model_entrypoint: ModelEntrypoint, device_id: str) -> str:
    """Create a simulation and return its id via the SIMULATION_CREATED signal."""
    captured: list[str] = []

    def capture(payload: SimulationCreatedPayload) -> None:
        captured.append(payload.simulation_id)

    model_entrypoint.signal_bus.subscribe(CoreSignals.SIMULATION_CREATED, capture)
    model_entrypoint.create_simulation(device_id)
    assert len(captured) == 1
    return captured[0]


def _model_with_server(
    tmp_path: Path,
) -> tuple[ModelEntrypoint, MockAdbServer]:
    state = MockAdbState(seed=303, initial_devices=0)
    server = MockAdbServer(state=state)
    client = MockAdbClient(state=state)
    model_entrypoint = ModelEntrypoint(
        paths=ApplicationPaths(tmp_path, tmp_path / "config", tmp_path / "src", "linux")
    )
    model_entrypoint._adb_server = server
    model_entrypoint._adb_client = client
    seed_adb_startup_for_entrypoint(model_entrypoint)
    return model_entrypoint, server


def test_reconcile_requires_initialized_adb_server(tmp_path: Path) -> None:
    model_entrypoint = ModelEntrypoint(
        paths=ApplicationPaths(tmp_path, tmp_path / "config", tmp_path / "src", "linux")
    )

    with pytest.raises(
        AttributeError,
        match="ADB server must be initialized before reconciling paired devices",
    ):
        model_entrypoint.reconcile_paired_devices([])


def test_list_connections_forwards_endpoint_observations(tmp_path: Path) -> None:
    """The entrypoint does not turn ADB listing rows into physical phones."""
    state = MockAdbState(seed=306, initial_devices=1)
    server = MockAdbServer(state=state)
    model = ModelEntrypoint(
        paths=ApplicationPaths(tmp_path, tmp_path / "config", tmp_path / "src", "linux")
    )

    observations = model.list_connections(server)

    assert len(observations) == 1
    assert isinstance(observations[0], AdbListedConnection)
    assert observations[0].connection.id == state._ordered_ids[0]


def test_reconcile_adds_newly_discovered_device(tmp_path: Path) -> None:
    """A handset absent from paired_devices is added."""
    model_entrypoint, server = _model_with_server(tmp_path)
    discovered = _phone("fresh-device", model="Pixel")

    result = model_entrypoint.reconcile_paired_devices([discovered])

    assert result.changes == (PhoneAdded(discovered.id),)
    assert server.paired_devices.get(discovered.id) is discovered
    assert server.paired_devices.get_by_connection_id("fresh-device") is discovered


def test_create_simulation_reuses_existing_device_simulation(tmp_path: Path) -> None:
    """Repeat selection of the same device must not create duplicate simulations."""
    model_entrypoint, server = _model_with_server(tmp_path)
    phone = _phone("device-1", model="Pixel")
    server.paired_devices.add(phone)

    first_simulation_id = _create_simulation_id(model_entrypoint, device_id=phone.id)

    captured: list[str] = []

    def capture(payload: SimulationCreatedPayload) -> None:
        captured.append(payload.simulation_id)

    model_entrypoint.signal_bus.subscribe(CoreSignals.SIMULATION_CREATED, capture)
    model_entrypoint.create_simulation(phone.id)
    second_simulation_id = first_simulation_id

    assert captured == []

    assert first_simulation_id == second_simulation_id
    assert model_entrypoint.get_simulation(first_simulation_id) is not None


def test_create_simulation_persists_last_active_device_id(tmp_path: Path) -> None:
    """Selected device id is written to the simulation repository index."""
    model_entrypoint, server = _model_with_server(tmp_path)
    phone = _phone("device-1", model="Pixel")
    server.paired_devices.add(phone)

    _create_simulation_id(model_entrypoint, device_id=phone.id)

    index_payload = json.loads(
        (tmp_path / "simulations" / "index.json").read_text(encoding="utf-8")
    )
    assert index_payload["last_active_device_id"] == phone.id


@pytest.mark.parametrize("returning_connection", ["usb-phone", "wifi-phone"])
def test_reconcile_retains_simulation_until_phone_is_selected_again(
    tmp_path: Path, returning_connection: str
) -> None:
    model_entrypoint, server = _model_with_server(tmp_path)
    stale_phone = _phone("usb-phone", hardware_serial="SERIAL")
    server.paired_devices.add(stale_phone)
    simulation_id = _create_simulation_id(model_entrypoint, device_id=stale_phone.id)
    map_path = model_entrypoint.paths.simulation_map_file(simulation_id)
    map_path.parent.mkdir()
    map_path.write_text("<html>saved map</html>", encoding="utf-8")
    model_entrypoint.set_simulation_map_file(simulation_id, map_path)
    model_entrypoint.set_simulation_spoofed_location(simulation_id, 48.2, 2.2)
    log_path = model_entrypoint.paths.simulation_log_file(simulation_id)
    saved_artifacts = (map_path.read_bytes(), log_path.read_bytes())
    restored: list[SimulationRestoredPayload] = []
    model_entrypoint.signal_bus.subscribe(
        CoreSignals.SIMULATION_RESTORED, restored.append
    )

    result = model_entrypoint.reconcile_paired_devices([])
    model_entrypoint.persist_simulations()

    assert result.changes == (PhoneRemoved(stale_phone.id),)
    assert server.paired_devices.get(stale_phone.id) is None
    assert model_entrypoint.get_simulation(simulation_id) is not None
    returning = _phone(returning_connection, hardware_serial="SERIAL")
    model_entrypoint.reconcile_paired_devices([returning])
    assert restored == []
    model_entrypoint.create_simulation(returning.id)

    assert [payload.simulation_id for payload in restored] == [simulation_id]
    saved = model_entrypoint.get_simulation(simulation_id)
    assert saved is not None
    assert saved.device is returning
    assert saved.spoofed_location.lat == 48.2
    assert saved.spoofed_location.lon == 2.2
    assert (map_path.read_bytes(), log_path.read_bytes()) == saved_artifacts
    index = json.loads(model_entrypoint.paths.simulation_index_file.read_text())
    assert index["simulations"] == [simulation_id]


@pytest.mark.parametrize("saved_serial", ["SERIAL-A", ""])
def test_reused_endpoint_creates_a_separate_simulation(
    tmp_path: Path, saved_serial: str
) -> None:
    model, server = _model_with_server(tmp_path)
    endpoint = "10.0.0.1:5555"
    original = _phone(endpoint, hardware_serial=saved_serial)
    server.paired_devices.add(original)
    original_id = _create_simulation_id(model, device_id=original.id)
    model.reconcile_paired_devices([])

    replacement = _phone(endpoint, hardware_serial="SERIAL-B")
    model.reconcile_paired_devices([replacement])
    replacement_id = _create_simulation_id(model, device_id=replacement.id)

    assert replacement_id != original_id
    retained = model.get_simulation(original_id)
    assert retained is not None
    assert retained.device is original


@pytest.mark.parametrize("recent_use", ["edit", "reopen"])
def test_51st_save_evicts_oldest_unused_simulation(
    tmp_path: Path,
    recent_use: str,
) -> None:
    model, server = _model_with_server(tmp_path)
    first_phone = _phone("first")
    victim_phone = _phone("oldest-unused")
    server.paired_devices.add(first_phone)
    server.paired_devices.add(victim_phone)
    first_id = _create_simulation_id(model, device_id=first_phone.id)
    first_save = model.get_simulation(first_id)
    assert first_save is not None
    first_save.last_used_at_ns = 1
    model.restore_persisted_simulation(
        Simulation(id="victim", device=victim_phone, last_used_at_ns=2)
    )
    for index in range(3, 51):
        model.restore_persisted_simulation(
            Simulation(
                id=f"save-{index}",
                device=_phone(f"phone-{index}"),
                last_used_at_ns=index,
            )
        )
    model.persist_simulations()
    index_before = json.loads(model.paths.simulation_index_file.read_text())
    assert len(index_before["simulations"]) == 50
    assert first_save.last_used_at_ns == 1
    assert model.paths.simulation_metadata_file("victim").exists()
    victim_map = model.paths.simulation_map_file("victim")
    victim_map.parent.mkdir()
    victim_map.write_text("<html>old map</html>", encoding="utf-8")
    model.paths.simulation_log_file("victim").write_text("old log", encoding="utf-8")

    if recent_use == "edit":
        model.set_simulation_real_location(first_id, 48.2, 2.2)
    else:
        model.create_simulation(first_phone.id)
    assert first_save.last_used_at_ns > 50
    fresh_phone = _phone("fresh")
    server.paired_devices.add(fresh_phone)
    fresh_id = _create_simulation_id(model, device_id=fresh_phone.id)

    assert model.get_simulation(first_id) is first_save
    assert model.get_simulation("victim") is None
    assert not model.paths.simulation_dir("victim").exists()
    victim_map.parent.mkdir(parents=True)
    victim_map.write_text("<html>late render</html>", encoding="utf-8")
    model.apply_result(RenderMapOutcome(simulation_id="victim", html_path=victim_map))
    assert not model.paths.simulation_dir("victim").exists()
    model.persist_simulations()
    index_after = json.loads(model.paths.simulation_index_file.read_text())
    assert len(index_after["simulations"]) == 50
    assert "victim" not in index_after["simulations"]
    assert fresh_id in index_after["simulations"]


def test_conflicting_refresh_preserves_repository_and_simulation(
    tmp_path: Path,
) -> None:
    """A conflict after a valid row aborts before model-side cleanup."""
    model_entrypoint, server = _model_with_server(tmp_path)
    canonical = _phone("usb-1", hardware_serial="SERIAL-1")
    server.paired_devices.add(canonical)
    simulation_id = _create_simulation_id(model_entrypoint, device_id=canonical.id)
    before = canonical.serialize()
    valid = _phone("new-1", hardware_serial="NEW-1")
    conflicting = _phone("usb-1", hardware_serial="SERIAL-2")

    with pytest.raises(ValueError, match="conflict"):
        model_entrypoint.reconcile_paired_devices([valid, conflicting])

    assert server.paired_devices.get(canonical.id) is canonical
    assert server.paired_devices.get(valid.id) is None
    assert canonical.serialize() == before
    assert model_entrypoint.get_simulation(simulation_id) is not None


def test_rejected_removal_preserves_linked_simulation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A rejected repository removal must not delete the phone's simulation."""
    model_entrypoint, server = _model_with_server(tmp_path)
    phone = _phone("stale-device")
    server.paired_devices.add(phone)
    simulation_id = _create_simulation_id(model_entrypoint, device_id=phone.id)
    monkeypatch.setattr(server.paired_devices, "remove", lambda item: False)

    report = model_entrypoint.reconcile_paired_devices([])

    assert report.has_changes is False
    assert phone in server.paired_devices
    assert model_entrypoint.get_simulation(simulation_id) is not None


def test_reconcile_updates_existing_device_in_place(tmp_path: Path) -> None:
    """Matching ADB ids refresh descriptor fields on the existing Phone instance."""
    model_entrypoint, server = _model_with_server(tmp_path)
    paired = _phone("device-1", model="Old model")
    server.paired_devices.add(paired)
    discovered = _phone("device-1", state="offline", model="New model")

    result = model_entrypoint.reconcile_paired_devices([discovered])

    assert result.changes == (PhoneUpdated(paired.id),)
    assert server.paired_devices.get(paired.id) is paired
    assert paired.descriptor.model == "New model"
    assert paired.connections[0].state == "offline"


def test_reconcile_matches_by_stable_key_when_adb_id_changes(tmp_path: Path) -> None:
    """Reconnects with a new ADB connection id keep the same paired Phone object."""
    model_entrypoint, server = _model_with_server(tmp_path)
    paired = _phone(
        "192.168.0.10:5555",
        hardware_serial="SER-RECONNECT",
        state="device",
        model="Old model",
    )
    server.paired_devices.add(paired)
    discovered = _phone(
        "192.168.0.10:37849",
        hardware_serial="SER-RECONNECT",
        state="device",
        model="Updated model",
    )

    result = model_entrypoint.reconcile_paired_devices([discovered])

    assert result.changes == (PhoneUpdated(paired.id),)
    assert server.paired_devices.get(paired.id) is paired
    assert server.paired_devices.get_by_connection_id("192.168.0.10:5555") is None
    assert server.paired_devices.get_by_connection_id("192.168.0.10:37849") is paired
    assert paired.descriptor.model == "Updated model"


def test_reconcile_persists_provisional_phone_identity_promotion(
    tmp_path: Path,
) -> None:
    model_entrypoint, server = _model_with_server(tmp_path)
    paired = _phone("device-1", model="Pixel")
    old_phone_id = paired.id
    server.paired_devices.add(paired)
    simulation_id = _create_simulation_id(model_entrypoint, device_id=old_phone_id)

    result = model_entrypoint.reconcile_paired_devices(
        [_phone("device-1", model="Pixel", hardware_serial="SERIAL-1")]
    )

    new_phone_id = "hw:v1:SERIAL-1"
    assert result.identity_changes == (
        PhoneIdentityChanged(old_phone_id, new_phone_id),
    )
    index_payload = json.loads(
        (tmp_path / "simulations" / "index.json").read_text(encoding="utf-8")
    )
    simulation_payload = json.loads(
        (tmp_path / "simulations" / simulation_id / "simulation.json").read_text(
            encoding="utf-8"
        )
    )
    assert index_payload["last_active_device_id"] == new_phone_id
    assert simulation_payload["device"]["id"] == new_phone_id


def test_reconcile_merge_preserves_absorbed_phone_simulation(tmp_path: Path) -> None:
    """An absorbed owner's simulation keeps its ID and persisted content."""
    model, server = _model_with_server(tmp_path)
    usb = _phone("usb-1")
    wifi = _phone("wifi-1", connectivity_type="wifi")
    server.paired_devices.add_all([usb, wifi])
    wifi_id = wifi.id
    simulation_id = _create_simulation_id(model, device_id=wifi_id)
    server.paired_devices.working_device = usb

    result = model.reconcile_paired_devices(
        [
            _phone("usb-1", hardware_serial="SERIAL-1"),
            _phone("wifi-1", hardware_serial="SERIAL-1", connectivity_type="wifi"),
        ]
    )

    simulation = model.get_simulation(simulation_id)
    assert simulation is not None
    assert simulation.device is usb
    assert result.merges == (PhoneMerged(wifi_id, usb.id),)
    assert server.paired_devices.working_device is usb
    index = json.loads(
        (tmp_path / "simulations" / "index.json").read_text(encoding="utf-8")
    )
    payload = json.loads(
        (tmp_path / "simulations" / simulation_id / "simulation.json").read_text(
            encoding="utf-8"
        )
    )
    assert index["last_active_device_id"] == usb.id
    assert payload["device"]["id"] == usb.id


def test_two_linked_simulations_abort_merge_before_mutation(tmp_path: Path) -> None:
    """Competing simulation histories cannot be chosen automatically."""
    model, server = _model_with_server(tmp_path)
    usb = _phone("usb-1")
    wifi = _phone("wifi-1", connectivity_type="wifi")
    server.paired_devices.add_all([usb, wifi])
    usb_simulation = _create_simulation_id(model, device_id=usb.id)
    wifi_simulation = _create_simulation_id(model, device_id=wifi.id)
    before = [(phone, phone.serialize()) for phone in server.paired_devices]
    valid = _phone("new-1", hardware_serial="NEW-1")

    with pytest.raises(ValueError, match="multiple linked simulations"):
        model.reconcile_paired_devices(
            [
                valid,
                _phone("usb-1", hardware_serial="SERIAL-1"),
                _phone("wifi-1", hardware_serial="SERIAL-1", connectivity_type="wifi"),
            ]
        )

    assert [(phone, phone.serialize()) for phone in server.paired_devices] == before
    assert server.paired_devices.get(valid.id) is None
    usb_state = model.get_simulation(usb_simulation)
    wifi_state = model.get_simulation(wifi_simulation)
    assert usb_state is not None and usb_state.device is usb
    assert wifi_state is not None and wifi_state.device is wifi


def test_reconcile_noop_when_discovery_matches_paired(tmp_path: Path) -> None:
    """Identical discovery payloads leave the repository untouched."""
    model_entrypoint, server = _model_with_server(tmp_path)
    paired = _phone("device-1", model="Pixel")
    server.paired_devices.add(paired)
    discovered = Phone(paired.connections[0], model="Pixel")

    assert paired.descriptor == discovered.descriptor
    result = model_entrypoint.reconcile_paired_devices([discovered])

    assert result.has_changes is False
    assert result.changes == ()
    assert server.paired_devices.get(paired.id) is paired


def test_reconcile_updates_connectivity_without_changing_stable_identity(
    tmp_path: Path,
) -> None:
    model_entrypoint, server = _model_with_server(tmp_path)
    paired = _phone(
        "device-1",
        state="device",
        model="Pixel",
        connectivity_type="usb",
    )
    server.paired_devices.add(paired)
    discovered = _phone(
        "device-1",
        state="device",
        model="Pixel",
        connectivity_type="wifi",
    )

    result = model_entrypoint.reconcile_paired_devices([discovered])

    assert result.changes == (PhoneUpdated(paired.id),)
    assert paired.connections[0].connectivity_type == "wifi"
    assert server.paired_devices.get(paired.id) is paired


def test_reconcile_preserves_simulation_reference_on_in_place_update(
    tmp_path: Path,
) -> None:
    """Simulations keep pointing at the same Phone object after descriptor refresh."""
    model_entrypoint, server = _model_with_server(tmp_path)
    paired = _phone("device-1", model="Old model")
    server.paired_devices.add(paired)
    simulation_id = _create_simulation_id(model_entrypoint, device_id=paired.id)
    discovered = _phone("device-1", model="New model")

    model_entrypoint.reconcile_paired_devices([discovered])

    simulation = model_entrypoint.get_simulation(simulation_id)
    assert simulation is not None
    assert simulation.device is paired
    assert simulation.device.descriptor.model == "New model"


def test_reconcile_does_not_merge_devices_on_tier2_stable_key_collision(
    tmp_path: Path,
) -> None:
    """Tier-2 fingerprint keys are not safe enough to rebind a different paired phone."""
    model_entrypoint, server = _model_with_server(tmp_path)
    paired_a = _phone("10.0.0.1:5555", model="Pixel 8")
    paired_b = _phone("10.0.0.2:5555", model="Pixel 8")
    discovered_a = _phone("10.0.0.1:44444", model="Pixel 8")
    discovered_b = _phone("10.0.0.2:5555", model="Pixel 8")
    for phone in (paired_a, paired_b, discovered_a, discovered_b):
        phone.manufacturer = "Google"
        phone.model = "Pixel 8"
        phone.hardware_serial = ""
        assert phone.stable_key.startswith("fp:v1:")
    server.paired_devices.add(paired_a)
    server.paired_devices.add(paired_b)

    result = model_entrypoint.reconcile_paired_devices([discovered_a, discovered_b])

    assert result.has_changes is True
    assert result.identity_changes == ()
    assert server.paired_devices.get_by_connection_id("10.0.0.1:5555") is None
    assert server.paired_devices.get_by_connection_id("10.0.0.1:44444") is discovered_a
    assert server.paired_devices.get_by_connection_id("10.0.0.2:5555") is paired_b
