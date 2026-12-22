from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from typing import Any, Self

import pytest

from application_paths import ApplicationPaths
from core import ADB_BINARY_BUILD_NUMBER, ADB_BINARY_BUILD_VERSION, ADB_BINARY_VERSION
from core.adb.adb_connection import AdbConnection
from core.adb.adb_mock import MockAdbClient, MockAdbServer, MockAdbState
from core.adb.binary import AdbBinary
from core.adb.client import AdbClient
from core.adb.listing import AdbListedConnection
from core.devices.phone import Phone, serialize_phone_collection
from core.devices.phone_repository import PhoneRepository
from core.entrypoint import ModelEntrypoint
from core.signals import (
    AdbServerStartedPayload,
    CoreSignal,
    CoreSignals,
    DevicesUpdatedPayload,
    SimulationCreatedPayload,
    SimulationRestoredPayload,
)
from core.simulation import Simulation, SimulationDiskStore, SimulationRepository
from core.tests.phone_test_factory import make_phone
from core.work import startup_work
from core.work.refresh_known_devices_work import phones_from_adb_listing
from core.work.startup_work import StartupCoreRuntimeWork, StartupOutcome


def _skip_shell_enrichment(_client: AdbClient, *, phones: list[Phone]) -> None:
    """Hold phone identities steady while tests exercise startup reconciliation."""


class ConnectionListingCountingMockAdbServer(MockAdbServer):
    """Mock server variant that counts ADB device list calls."""

    def __init__(self: Self, *, state: MockAdbState) -> None:
        self.list_connections_calls = 0
        super().__init__(state=state)

    def list_connections(self: Self) -> list[AdbListedConnection]:
        self.list_connections_calls += 1
        return super().list_connections()


@pytest.fixture
def application_paths(tmp_path: Path) -> ApplicationPaths:
    """Keep startup and entrypoint persistence inside pytest's temporary path."""
    return ApplicationPaths(
        application_dir=tmp_path,
        config_dir=tmp_path / "config",
        source_dir=tmp_path,
        platform="linux",
    )


def _startup_work(
    paths: ApplicationPaths,
    *,
    use_mock_adb: bool,
) -> StartupCoreRuntimeWork:
    adb_binary_path = paths.mock_adb_binary if use_mock_adb else paths.adb_binary
    return StartupCoreRuntimeWork(
        use_mock_adb=use_mock_adb,
        adb_binary_path=adb_binary_path,
        simulations_dir=paths.simulations_dir,
    )


def test_ensure_adb_binary_executable_passes_for_executable_file(
    tmp_path: Path,
) -> None:
    adb_path = tmp_path / "adb"
    adb_path.write_text("#!/bin/sh\n", encoding="utf-8")
    adb_path.chmod(0o700)

    startup_work._ensure_adb_binary_executable(adb_path)


def test_create_adb_client_owns_its_executor(tmp_path: Path) -> None:
    binary_path = tmp_path / "adb"

    client = startup_work._create_adb_client(binary_path)

    assert client._executor.binary.path == binary_path


def test_ensure_adb_binary_executable_raises_for_non_executable_file(
    tmp_path: Path,
) -> None:
    adb_path = tmp_path / "adb"
    adb_path.write_text("#!/bin/sh\n", encoding="utf-8")
    adb_path.chmod(0o600)

    if os.access(adb_path, os.X_OK):
        pytest.skip("Platform reports the fixture file as executable")

    with pytest.raises(PermissionError, match="ADB binary is not executable"):
        startup_work._ensure_adb_binary_executable(adb_path)


def test_start_adb_server_checks_binary_before_constructing_server(
    application_paths: ApplicationPaths,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adb_path = application_paths.adb_binary
    adb_path.parent.mkdir(parents=True)
    adb_path.write_text("#!/bin/sh\n", encoding="utf-8")
    calls: list[str] = []

    class FakeAdbServer:
        def __init__(self: Self, binary: AdbBinary) -> None:
            calls.append("construct")
            self.binary = binary
            self.paired_devices = PhoneRepository()

        def start(self: Self) -> None:
            calls.append("start")

        def list_connections(self: Self) -> list[AdbListedConnection]:
            calls.append("list_connections")
            return []

        def refresh_mdns_availability(self: Self) -> bool:
            calls.append("refresh_mdns_availability")
            return True

        def refresh_network_availability(self: Self) -> bool:
            calls.append("refresh_network_availability")
            return True

        @classmethod
        def get_binary_version(cls: type[Self], binary: AdbBinary) -> AdbBinary:
            calls.append("version")
            return AdbBinary(
                path=binary.path,
                version=ADB_BINARY_VERSION,
                build_version=ADB_BINARY_BUILD_VERSION,
                build_number=ADB_BINARY_BUILD_NUMBER,
            )

    def fake_ensure(path: Path) -> None:
        assert path == adb_path
        calls.append("ensure")

    monkeypatch.setattr(startup_work, "_ensure_adb_binary_executable", fake_ensure)
    monkeypatch.setattr(startup_work, "AdbServer", FakeAdbServer)

    server = startup_work._start_adb_server(adb_path)

    assert isinstance(server, FakeAdbServer)
    assert calls == [
        "ensure",
        "version",
        "construct",
        "start",
        "refresh_mdns_availability",
        "refresh_network_availability",
    ]
    assert list(server.paired_devices) == []


def test_start_adb_server_rejects_binary_version_mismatch(
    application_paths: ApplicationPaths,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adb_path = application_paths.adb_binary
    adb_path.parent.mkdir(parents=True)
    adb_path.write_text("#!/bin/sh\n", encoding="utf-8")
    constructed: list[AdbBinary] = []

    class FakeAdbServer:
        def __init__(self: Self, binary: AdbBinary) -> None:
            constructed.append(binary)

        @classmethod
        def get_binary_version(cls: type[Self], binary: AdbBinary) -> AdbBinary:
            return AdbBinary(
                path=binary.path,
                version="Android Debug Bridge version 9.9.9",
                build_version=ADB_BINARY_BUILD_VERSION,
                build_number=ADB_BINARY_BUILD_NUMBER,
            )

    monkeypatch.setattr(
        startup_work, "_ensure_adb_binary_executable", lambda _path: None
    )
    monkeypatch.setattr(startup_work, "AdbServer", FakeAdbServer)

    with pytest.raises(RuntimeError, match="frozen metadata"):
        startup_work._start_adb_server(adb_path)

    assert constructed == []


def test_startup_mock_enriches_devices(
    application_paths: ApplicationPaths,
) -> None:
    outcome = _startup_work(application_paths, use_mock_adb=True).run()
    assert outcome.adb_server is not None
    assert outcome.adb_client is not None
    assert outcome.adb_server.binary.path == application_paths.mock_adb_binary
    assert outcome.adb_client.binary.path == application_paths.mock_adb_binary
    assert len(outcome.devices) >= 1
    phone = outcome.devices[0]
    assert phone.descriptor.manufacturer.strip()
    assert phone.descriptor.os.strip()
    assert phone.descriptor.android_api_level is not None


def test_startup_lists_once_after_server_and_client_start(
    application_paths: ApplicationPaths,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = MockAdbState(seed=909, initial_devices=2)
    server = ConnectionListingCountingMockAdbServer(state=state)
    client = MockAdbClient(state=state)
    startup_work._initialize_adb_server(server)
    assert server.list_connections_calls == 0

    monkeypatch.setattr(startup_work, "_start_adb_server", lambda _path: server)
    monkeypatch.setattr(
        startup_work,
        "_create_adb_client",
        lambda _path: client,
    )

    outcome = _startup_work(application_paths, use_mock_adb=False).run()

    assert server.list_connections_calls == 1
    assert outcome.devices == list(server.paired_devices)
    assert len(outcome.devices) == 2
    assert all(phone.descriptor.manufacturer.strip() for phone in outcome.devices)


def test_startup_groups_usb_and_wifi_before_repository_registration(
    application_paths: ApplicationPaths,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One handset on two transports remains one canonical phone at startup."""
    state = MockAdbState(seed=909, initial_devices=1)
    wifi_id = state._ordered_ids[0]
    profile = state._profiles[wifi_id]
    usb_id = "USB-1"
    state._profiles[usb_id] = replace(profile, transport_id=99)
    state._ordered_ids.insert(0, usb_id)
    server = MockAdbServer(state=state)
    client = MockAdbClient(state=state)
    previous = Phone(
        AdbConnection.observed("previous-usb", state="device"),
        hardware_serial=profile.ro_serialno,
    )
    simulations = SimulationRepository(application_paths.simulations_dir)
    simulations.add(Simulation(id="sim-1", device=previous, active=True))
    simulations.write_all()
    monkeypatch.setattr(startup_work, "_start_adb_server", lambda _path: server)
    monkeypatch.setattr(startup_work, "_create_adb_client", lambda _path: client)

    outcome = _startup_work(application_paths, use_mock_adb=False).run()

    assert len(outcome.devices) == 1
    canonical = outcome.devices[0]
    assert server.paired_devices.get(canonical.id) is canonical
    assert {connection.id for connection in canonical.connections} == {usb_id, wifi_id}
    assert server.paired_devices.get_by_connection_id(usb_id) is canonical
    assert server.paired_devices.get_by_connection_id(wifi_id) is canonical
    assert canonical.target_connection is not None
    assert canonical.target_connection.id == usb_id
    assert len(outcome.simulations) == 1
    assert outcome.simulations[0].device is canonical

    model = ModelEntrypoint(paths=application_paths)
    updates: list[DevicesUpdatedPayload] = []

    def capture_update(payload: DevicesUpdatedPayload) -> None:
        updates.append(payload)

    model.signal_bus.subscribe(CoreSignals.DEVICES_UPDATED, capture_update)
    StartupCoreRuntimeWork.apply_main_thread(model, outcome)
    assert len(updates) == 1
    assert len(updates[0].devices) == 1


def test_startup_conflict_does_not_publish_devices(
    application_paths: ApplicationPaths,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Contradictory endpoint ownership aborts before model assignment."""
    state = MockAdbState(seed=910, initial_devices=0)
    state.ensure_profile_for_id("usb-1").ro_serialno = "SERIAL-OTHER"
    server = MockAdbServer(state=state)
    canonical = make_phone(
        id="usb-1", state="device", hardware_serial="SERIAL-ORIGINAL"
    )
    server.paired_devices.add(canonical)
    before = canonical.serialize()
    monkeypatch.setattr(startup_work, "_start_adb_server", lambda _path: server)
    monkeypatch.setattr(
        startup_work, "_create_adb_client", lambda _path: MockAdbClient(state=state)
    )
    model = ModelEntrypoint(paths=application_paths)
    emitted: list[CoreSignal[Any]] = []
    model.emit_core_signal = lambda signal, payload: emitted.append(signal)  # type: ignore[method-assign]

    with pytest.raises(ValueError, match="conflict") as error:
        _startup_work(application_paths, use_mock_adb=False).run()
    StartupCoreRuntimeWork.apply_failure_main_thread(model, error.value)

    assert server.paired_devices.get(canonical.id) is canonical
    assert canonical.serialize() == before
    assert model.adb_server is None
    assert CoreSignals.ADB_SERVER_STARTED not in emitted
    assert CoreSignals.DEVICES_UPDATED not in emitted


@pytest.mark.parametrize("use_mock_adb", [True, False], ids=["flag", "environment"])
def test_model_startup_keeps_real_saves_and_reopens_mock_saves(
    application_paths: ApplicationPaths,
    monkeypatch: pytest.MonkeyPatch,
    *,
    use_mock_adb: bool,
) -> None:
    if use_mock_adb:
        monkeypatch.delenv("AROW_USE_MOCK_ADB", raising=False)
    else:
        monkeypatch.setenv("AROW_USE_MOCK_ADB", " YeS ")
    monkeypatch.setenv("AROW_MOCK_ADB_SEED", "111")

    real_phone = make_phone("real-phone", hardware_serial="REAL123", state="device")
    real_simulation_id = "real-simulation"
    real_map_file = application_paths.simulation_map_file(real_simulation_id)
    real_map_file.parent.mkdir(parents=True)
    real_map_file.write_text("<html>Real phone map</html>", encoding="utf-8")
    real_repository = SimulationRepository(application_paths.simulations_dir)
    real_repository.add(
        Simulation(id=real_simulation_id, device=real_phone, map_file=real_map_file)
    )
    real_repository.last_active_device_id = real_phone.id
    real_files = (
        application_paths.simulation_index_file,
        application_paths.simulation_metadata_file(real_simulation_id),
        application_paths.simulation_log_file(real_simulation_id),
        real_map_file,
    )
    real_contents = [path.read_bytes() for path in real_files]

    model = ModelEntrypoint(use_mock_adb=use_mock_adb, paths=application_paths)
    outcome = model.startup()
    assert [path.read_bytes() for path in real_files] == real_contents
    assert outcome.simulations == []
    model.apply_result(outcome)

    created_ids: list[str] = []

    def capture_created(payload: SimulationCreatedPayload) -> None:
        created_ids.append(payload.simulation_id)

    model.signal_bus.subscribe(CoreSignals.SIMULATION_CREATED, capture_created)
    mock_phone = next(phone for phone in outcome.devices if phone.target_connection)
    model.create_simulation(mock_phone.id)
    (simulation_id,) = created_ids
    mock_simulation_dir = (
        application_paths.application_dir / "mock-simulations" / simulation_id
    )
    assert model.simulation_map_output_dir(simulation_id) == mock_simulation_dir / "map"
    mock_map_file = mock_simulation_dir / "map" / f"{simulation_id}.html"
    mock_map_file.parent.mkdir()
    mock_map_file.write_text("<html>Mock phone map</html>", encoding="utf-8")
    model.set_simulation_map_file(simulation_id, mock_map_file)
    model.persist_simulations()

    reopened = ModelEntrypoint(use_mock_adb=use_mock_adb, paths=application_paths)
    reopened_outcome = reopened.startup()
    reopened.apply_result(reopened_outcome)
    assert reopened_outcome.last_active_device_id == mock_phone.id
    assert reopened.get_map_file_for_simulation(simulation_id) == mock_map_file
    assert not reopened.is_map_rendered_for_simulation(simulation_id)
    current_map_file = mock_map_file.with_name(
        application_paths.simulation_map_file(simulation_id).name
    )
    current_map_file.write_text("<html>Current marker payload</html>", encoding="utf-8")
    reopened.set_simulation_map_file(simulation_id, current_map_file)
    assert reopened.is_map_rendered_for_simulation(simulation_id)
    assert [path.read_bytes() for path in real_files] == real_contents


def test_startup_run_loads_persisted_simulations_for_paired_devices(
    application_paths: ApplicationPaths,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(startup_work, "mock_adb_seed_from_env", lambda: 111)
    first_outcome = _startup_work(application_paths, use_mock_adb=True).run()
    phone = first_outcome.devices[0]
    repository = SimulationRepository(application_paths.simulations_dir)
    simulation = Simulation(id="sim-1", device=phone, active=True)
    repository.add(simulation)
    repository.write_all()

    second_outcome = _startup_work(application_paths, use_mock_adb=True).run()

    assert len(second_outcome.simulations) == 1
    assert second_outcome.simulations[0].id == "sim-1"
    loaded_phone = second_outcome.simulations[0].device
    assert loaded_phone is not None
    assert loaded_phone.id == phone.id
    assert second_outcome.adb_server is not None
    paired_from_outcome = {
        paired_phone.id: paired_phone
        for paired_phone in second_outcome.adb_server.paired_devices
    }
    assert loaded_phone is paired_from_outcome[phone.id]


def test_shutdown_before_startup_applies_preserves_saved_index(
    application_paths: ApplicationPaths,
) -> None:
    repository = SimulationRepository(application_paths.simulations_dir)
    phone = make_phone("temporarily-unavailable", state="device")
    repository.add(Simulation(id="saved", device=phone))
    repository.last_active_device_id = phone.id
    expected_index = application_paths.simulation_index_file.read_bytes()

    model = ModelEntrypoint(paths=application_paths)
    model.persist_simulations()

    assert application_paths.simulation_index_file.read_bytes() == expected_index


def test_mock_startup_prunes_only_its_own_saves_and_keeps_absent_phones(
    application_paths: ApplicationPaths,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AROW_MOCK_ADB_SEED", "111")
    mock_dir = application_paths.application_dir / "mock-simulations"
    returning_phone = make_phone("absent-50", state="device", hardware_serial="SER-50")
    for save_dir in (application_paths.simulations_dir, mock_dir):
        SimulationDiskStore(save_dir).write_all(
            [
                Simulation(
                    id=f"sim-{index}",
                    device=make_phone(
                        f"absent-{index}", hardware_serial=f"SER-{index}"
                    ),
                    last_used_at_ns=index,
                )
                for index in range(51)
            ],
            last_active_device_id=returning_phone.id,
        )
    real_index = application_paths.simulation_index_file.read_bytes()

    model = ModelEntrypoint(use_mock_adb=True, paths=application_paths)
    outcome = model.startup()
    model.apply_result(outcome)

    assert outcome.last_active_device_id == returning_phone.id
    assert [simulation.id for simulation in outcome.simulations] == [
        f"sim-{index}" for index in range(1, 51)
    ]
    assert not (mock_dir / "sim-0").exists()
    assert application_paths.simulation_dir("sim-0").exists()
    assert application_paths.simulation_index_file.read_bytes() == real_index
    retained = model.get_simulation("sim-50")
    assert retained is not None
    model.reconcile_paired_devices([returning_phone])
    assert retained.device is not returning_phone
    model.create_simulation(returning_phone.id)

    assert retained.device is returning_phone
    assert model.get_simulation("sim-50") is retained
    assert len(list(mock_dir.glob("*/simulation.json"))) == 50


def test_startup_run_includes_last_active_device_id_in_outcome(
    application_paths: ApplicationPaths,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(startup_work, "mock_adb_seed_from_env", lambda: 111)
    first_outcome = _startup_work(application_paths, use_mock_adb=True).run()
    phone = first_outcome.devices[0]
    repository = SimulationRepository(application_paths.simulations_dir)
    simulation = Simulation(id="sim-1", device=phone, active=True)
    repository.add(simulation)
    repository.last_active_device_id = phone.id
    repository.write_all()

    second_outcome = _startup_work(application_paths, use_mock_adb=True).run()

    assert second_outcome.last_active_device_id == phone.id


def test_startup_apply_restores_last_active_device_when_online(
    application_paths: ApplicationPaths,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(startup_work, "mock_adb_seed_from_env", lambda: 111)
    first_outcome = _startup_work(application_paths, use_mock_adb=True).run()
    phone = first_outcome.devices[0]
    repository = SimulationRepository(application_paths.simulations_dir)
    simulation = Simulation(id="sim-1", device=phone, active=True)
    repository.add(simulation)
    repository.last_active_device_id = phone.id
    repository.write_all()

    second_outcome = _startup_work(application_paths, use_mock_adb=True).run()
    model_entrypoint = ModelEntrypoint(paths=application_paths)
    simulation_created: list[str] = []

    def capture(payload: SimulationCreatedPayload) -> None:
        simulation_created.append(payload.simulation_id)

    model_entrypoint.signal_bus.subscribe(
        CoreSignals.SIMULATION_CREATED,
        capture,
    )

    StartupCoreRuntimeWork.apply_main_thread(model_entrypoint, second_outcome)

    assert model_entrypoint.adb_server is second_outcome.adb_server
    restored = model_entrypoint.get_simulation("sim-1")
    assert restored is not None
    assert simulation_created == []
    assert second_outcome.adb_server is not None
    working_device = second_outcome.adb_server.get_working_device()
    assert working_device is not None
    assert working_device.id == phone.id


@pytest.mark.parametrize(
    ("saved_serial", "observed_serial"),
    [("SERIAL-A", "SERIAL-B"), ("", "")],
    ids=["different-hardware", "same-legacy-id-without-hardware"],
)
def test_startup_does_not_restore_by_reused_endpoint(
    application_paths: ApplicationPaths,
    monkeypatch: pytest.MonkeyPatch,
    saved_serial: str,
    observed_serial: str,
) -> None:
    endpoint = "10.0.0.1:5555"
    saved_phone = make_phone(endpoint, state="device", hardware_serial=saved_serial)
    repository = SimulationRepository(application_paths.simulations_dir)
    repository.add(Simulation(id="saved", device=saved_phone))
    repository.last_active_device_id = saved_phone.id
    metadata_file = repository.simulation_metadata_file("saved")
    expected_metadata = metadata_file.read_bytes()

    observed_phone = make_phone(
        endpoint, state="device", hardware_serial=observed_serial
    )
    state = MockAdbState(seed=222, initial_devices=0)
    state.ensure_profile_for_id(endpoint)
    server = MockAdbServer(state=state)
    server.paired_devices.add(observed_phone)
    monkeypatch.setattr(startup_work, "_start_adb_server", lambda _path: server)
    monkeypatch.setattr(
        startup_work, "_create_adb_client", lambda _path: MockAdbClient(state=state)
    )
    monkeypatch.setattr(
        startup_work,
        "enrich_phones_with_adb_shell_properties",
        _skip_shell_enrichment,
    )

    model = ModelEntrypoint(paths=application_paths)
    restored: list[SimulationRestoredPayload] = []
    created: list[SimulationCreatedPayload] = []
    model.signal_bus.subscribe(CoreSignals.SIMULATION_RESTORED, restored.append)
    model.signal_bus.subscribe(CoreSignals.SIMULATION_CREATED, created.append)
    outcome = model.startup()
    model.apply_result(outcome)

    assert server.paired_devices.get(observed_phone.id) is observed_phone
    assert outcome.last_active_device_id == saved_phone.id
    assert restored == []
    assert created == []
    (retained,) = outcome.simulations
    assert retained.device is not observed_phone
    assert metadata_file.read_bytes() == expected_metadata


def test_startup_apply_restores_last_active_device_after_adb_id_rebind(
    application_paths: ApplicationPaths,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    phone = make_phone(
        id="device-old",
        name="Pixel",
        os="14",
        state="device",
        hardware_serial="SER-123",
    )
    repository = SimulationRepository(application_paths.simulations_dir)
    simulation = Simulation(id="sim-1", device=phone, active=True)
    repository.add(simulation)
    repository.last_active_device_id = phone.id
    repository.write_all()

    rebound_phone = make_phone(
        id="device-new",
        name=phone.name,
        state="device",
        hardware_serial=phone.hardware_serial,
    )
    rebound_phone.os = phone.os
    rebound_state = MockAdbState(seed=222, initial_devices=0)
    rebound_state.ensure_profile_for_id("device-new")
    rebound_server = MockAdbServer(state=rebound_state)
    rebound_server.paired_devices.add(rebound_phone)
    rebound_client = MockAdbClient(state=rebound_state)
    monkeypatch.setattr(startup_work, "_start_adb_server", lambda _path: rebound_server)
    monkeypatch.setattr(
        startup_work,
        "_create_adb_client",
        lambda _path: rebound_client,
    )
    monkeypatch.setattr(
        startup_work,
        "enrich_phones_with_adb_shell_properties",
        _skip_shell_enrichment,
    )

    second_outcome = _startup_work(application_paths, use_mock_adb=False).run()
    model_entrypoint = ModelEntrypoint(paths=application_paths)
    simulation_restored: list[str] = []

    def capture(payload: SimulationRestoredPayload) -> None:
        simulation_restored.append(payload.simulation_id)

    model_entrypoint.signal_bus.subscribe(
        CoreSignals.SIMULATION_RESTORED,
        capture,
    )
    StartupCoreRuntimeWork.apply_main_thread(model_entrypoint, second_outcome)

    assert second_outcome.last_active_device_id == rebound_phone.id
    assert len(second_outcome.simulations) == 1
    assert second_outcome.simulations[0].device is rebound_phone
    repository = SimulationRepository(application_paths.simulations_dir)
    assert repository.last_active_device_id == rebound_phone.id
    assert simulation_restored == ["sim-1"]
    working_device = rebound_server.get_working_device()
    assert working_device is rebound_phone


def test_startup_apply_skips_last_active_device_when_offline(
    application_paths: ApplicationPaths,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(startup_work, "mock_adb_seed_from_env", lambda: 111)
    first_outcome = _startup_work(application_paths, use_mock_adb=True).run()
    phone = first_outcome.devices[0]
    phone.add_connection(replace(phone.connections[0], state="offline"))
    repository = SimulationRepository(application_paths.simulations_dir)
    simulation = Simulation(id="sim-1", device=phone, active=True)
    repository.add(simulation)
    repository.last_active_device_id = phone.id
    repository.write_all()

    second_outcome = _startup_work(application_paths, use_mock_adb=True).run()
    assert second_outcome.adb_server is not None
    paired_phone = second_outcome.adb_server.paired_devices.get(phone.id)
    assert paired_phone is not None
    paired_phone.add_connection(replace(paired_phone.connections[0], state="offline"))

    model_entrypoint = ModelEntrypoint(paths=application_paths)
    simulation_created: list[str] = []

    def capture(payload: SimulationCreatedPayload) -> None:
        simulation_created.append(payload.simulation_id)

    model_entrypoint.signal_bus.subscribe(
        CoreSignals.SIMULATION_CREATED,
        capture,
    )

    StartupCoreRuntimeWork.apply_main_thread(model_entrypoint, second_outcome)

    assert simulation_created == []
    third_outcome = _startup_work(application_paths, use_mock_adb=True).run()
    assert third_outcome.last_active_device_id == phone.id


def test_startup_apply_binds_mock_runtime_and_emits_startup_signals(
    application_paths: ApplicationPaths,
) -> None:
    state = MockAdbState(seed=111, initial_devices=1)
    server = MockAdbServer(state=state)
    client = MockAdbClient(state=state)
    devices = phones_from_adb_listing(server.list_connections())
    model_entrypoint = ModelEntrypoint(paths=application_paths)
    emitted: list[tuple[CoreSignal[Any], object]] = []
    model_entrypoint.emit_core_signal = lambda signal, payload: emitted.append(  # type: ignore[method-assign]
        (signal, payload)
    )

    StartupCoreRuntimeWork.apply_main_thread(
        model_entrypoint,
        StartupOutcome(adb_server=server, adb_client=client, devices=devices),
    )

    assert model_entrypoint.adb_server is server
    assert model_entrypoint.adb_client is client
    assert emitted == [
        (
            CoreSignals.ADB_SERVER_STARTED,
            AdbServerStartedPayload(adb_binary_path=str(server.binary.path)),
        ),
        (
            CoreSignals.DEVICES_UPDATED,
            DevicesUpdatedPayload(
                devices=serialize_phone_collection(devices),
            ),
        ),
    ]


def test_startup_apply_restores_persisted_simulations(
    application_paths: ApplicationPaths,
) -> None:
    phone = make_phone(id="device-1", state="device", model="Pixel")
    simulation = Simulation(id="sim-1", device=phone, active=True)
    state = MockAdbState(seed=111, initial_devices=1)
    server = MockAdbServer(state=state)
    client = MockAdbClient(state=state)
    devices = phones_from_adb_listing(server.list_connections())
    model_entrypoint = ModelEntrypoint(paths=application_paths)

    StartupCoreRuntimeWork.apply_main_thread(
        model_entrypoint,
        StartupOutcome(
            adb_server=server,
            adb_client=client,
            devices=devices,
            simulations=[simulation],
        ),
    )

    restored = model_entrypoint.get_simulation("sim-1")
    assert restored is simulation
    assert restored is not None
    assert restored.device is phone
    assert restored.active is True
