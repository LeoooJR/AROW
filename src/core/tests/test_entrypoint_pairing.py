"""Canonical repository behavior when a pairing worker completes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from application_paths import ApplicationPaths
from core.adb.adb_connection import AdbConnection
from core.adb.adb_mock import MockAdbClient, MockAdbServer, MockAdbState
from core.devices.phone import Phone
from core.entrypoint import ModelEntrypoint
from core.signals import CoreSignals, DevicesUpdatedPayload, SimulationCreatedPayload
from core.tests.signal_test_helpers import seed_adb_startup_for_entrypoint

pytestmark = pytest.mark.devices


def _phone(connection_id: str, *, serial: str = "", state: str = "device") -> Phone:
    """Build one pairing or discovery observation."""
    return Phone(
        AdbConnection.observed(connection_id, state=state),
        hardware_serial=serial,
    )


def _model(tmp_path: Path) -> tuple[ModelEntrypoint, MockAdbServer]:
    """Build a model with an isolated mock ADB repository."""
    state = MockAdbState(seed=901, initial_devices=0)
    server = MockAdbServer(state=state)
    model = ModelEntrypoint(
        paths=ApplicationPaths(tmp_path, tmp_path / "config", tmp_path / "src", "linux")
    )
    model.adb_server = server
    model.adb_client = MockAdbClient(state=state)
    seed_adb_startup_for_entrypoint(model)
    return model, server


def test_pairing_registers_a_new_canonical_phone(tmp_path: Path) -> None:
    model, server = _model(tmp_path)
    paired = _phone("wifi-1", serial="SER-1")
    updates: list[DevicesUpdatedPayload] = []

    def capture_update(payload: DevicesUpdatedPayload) -> None:
        updates.append(payload)

    model.signal_bus.subscribe(CoreSignals.DEVICES_UPDATED, capture_update)

    canonical = model.register_paired_device(paired)

    assert canonical is paired
    assert server.paired_devices.get(paired.id) is paired
    assert server.paired_devices.get_by_connection_id("wifi-1") is paired
    assert len(updates) == 1
    assert updates[0].devices == [paired.serialize()]
    assert updates[0].phone_id_rebindings == {}


def test_pairing_merges_wifi_with_canonical_usb_phone(tmp_path: Path) -> None:
    model, server = _model(tmp_path)
    usb = _phone("usb-1", serial="SER-1")
    usb.apply_shell_enrichment(
        manufacturer="Google",
        model="Pixel 8",
        shell_device_name="Workbench",
        os="15",
        android_api_level=35,
        hardware_serial="SER-1",
    )
    server.paired_devices.add(usb)
    server.set_working_device(usb)
    wifi = _phone("192.168.1.4:5555", serial="SER-1")

    canonical = model.register_paired_device(wifi)

    assert canonical is usb
    assert len(server.paired_devices) == 1
    assert server.paired_devices.get_by_connection_id("usb-1") is usb
    assert server.paired_devices.get_by_connection_id("192.168.1.4:5555") is usb
    assert server.get_working_device() is usb
    assert usb.target_connection is not None
    assert usb.target_connection.id == "usb-1"
    assert usb.name == "Workbench"
    assert usb.model == "Pixel 8"
    assert usb.os == "15"


def test_pairing_refreshes_an_owned_endpoint_without_replacing_its_phone(
    tmp_path: Path,
) -> None:
    model, server = _model(tmp_path)
    canonical = _phone("usb-1", serial="SER-1", state="offline")
    previous_connection = canonical.connections[0]
    server.paired_devices.add(canonical)
    paired = _phone("usb-1", serial="SER-1")

    resolved = model.register_paired_device(paired)

    assert resolved is canonical
    assert len(server.paired_devices) == 1
    assert canonical.connection_by_id("usb-1") is paired.connections[0]
    assert canonical.connection_by_id("usb-1") is not previous_connection
    assert server.paired_devices.get_by_connection_id("usb-1") is canonical


def test_pairing_promotes_owned_endpoint_and_rebinds_simulation(
    tmp_path: Path,
) -> None:
    model, server = _model(tmp_path)
    provisional = _phone("usb-1")
    server.paired_devices.add(provisional)
    old_id = provisional.id
    created: list[SimulationCreatedPayload] = []
    updates: list[DevicesUpdatedPayload] = []

    def capture_created(payload: SimulationCreatedPayload) -> None:
        created.append(payload)

    def capture_update(payload: DevicesUpdatedPayload) -> None:
        updates.append(payload)

    model.signal_bus.subscribe(CoreSignals.SIMULATION_CREATED, capture_created)
    model.signal_bus.subscribe(CoreSignals.DEVICES_UPDATED, capture_update)
    model.create_simulation(old_id)
    simulation_id = created[0].simulation_id
    paired = _phone("usb-1", serial="SER-1")

    canonical = model.register_paired_device(paired)

    assert canonical is provisional
    assert canonical.id == "hw:v1:SER-1"
    assert server.paired_devices.get(old_id) is None
    assert server.paired_devices.get(canonical.id) is provisional
    assert server.paired_devices.get_by_connection_id("usb-1") is provisional
    simulation = model.get_simulation(simulation_id)
    assert simulation is not None
    assert simulation.device is provisional
    index = json.loads(
        (tmp_path / "simulations" / "index.json").read_text(encoding="utf-8")
    )
    assert index["last_active_device_id"] == canonical.id
    assert updates[-1].phone_id_rebindings == {old_id: canonical.id}


def test_pairing_rejects_conflicting_identity_and_endpoint_owners(
    tmp_path: Path,
) -> None:
    model, server = _model(tmp_path)
    first = _phone("usb-1", serial="SER-1")
    second = _phone("usb-2", serial="SER-2")
    server.paired_devices.add(first)
    server.paired_devices.add(second)
    updates: list[DevicesUpdatedPayload] = []

    def capture_update(payload: DevicesUpdatedPayload) -> None:
        updates.append(payload)

    model.signal_bus.subscribe(CoreSignals.DEVICES_UPDATED, capture_update)
    conflicting = _phone("usb-2", serial="SER-1")

    with pytest.raises(ValueError, match="different phones"):
        model.register_paired_device(conflicting)

    assert len(server.paired_devices) == 2
    assert server.paired_devices.get_by_connection_id("usb-1") is first
    assert server.paired_devices.get_by_connection_id("usb-2") is second
    assert first.connection_by_id("usb-2") is None
    assert updates == []


def test_pairing_does_not_match_tier_two_metadata_only(tmp_path: Path) -> None:
    model, server = _model(tmp_path)
    first = _phone("usb-1")
    second = _phone("wifi-2")
    for phone in (first, second):
        phone.apply_shell_enrichment(
            manufacturer="Google",
            model="Pixel 8",
            shell_device_name="",
            os="15",
            android_api_level=35,
            hardware_serial="",
        )
    assert first.stable_key == second.stable_key
    server.paired_devices.add(first)

    canonical = model.register_paired_device(second)

    assert canonical is second
    assert len(server.paired_devices) == 2
