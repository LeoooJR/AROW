"""
Tests for faker-backed mock ADB (no real adb binary; not marked ``@pytest.mark.adb``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from application_paths import APPLICATION_PATHS, ApplicationPaths
from core import ADB_BINARY_BUILD_NUMBER, ADB_BINARY_BUILD_VERSION, ADB_BINARY_VERSION
from core.adb.adb_mock import (
    MockAdbClient,
    MockAdbServer,
    MockAdbState,
    MockAdbTransport,
)
from core.adb.binary import AdbBinary
from core.adb.command import AdbCommands, AdbCommandSpec, AdbRetryPolicy
from core.adb.exceptions import AdbClientException
from core.adb.listing import AdbListedConnection
from core.devices.phone import Phone
from core.entrypoint import ModelEntrypoint
from core.signals import CoreSignal, CoreSignals

pytestmark = [pytest.mark.mock_adb]


def test_mock_server_reports_mdns_available() -> None:
    server = MockAdbServer(state=MockAdbState(seed=808, initial_devices=1))

    server.refresh_mdns_availability()

    assert server.mdns_available is True


def test_mock_server_construction_has_no_lifecycle_side_effects() -> None:
    server = MockAdbServer(state=MockAdbState(seed=806, initial_devices=2))

    assert server.history == {}
    assert list(server.paired_devices) == []
    assert server.mdns_available is False
    assert server.network_available is False


def test_mock_runtime_defaults_use_centralized_binary_path() -> None:
    state = MockAdbState(seed=807, initial_devices=1)

    assert MockAdbServer(state=state).binary.path == APPLICATION_PATHS.mock_adb_binary
    assert MockAdbClient(state=state).binary.path == APPLICATION_PATHS.mock_adb_binary


def test_mock_server_mdns_check_output_matches_parser() -> None:
    server = MockAdbServer(state=MockAdbState(seed=809, initial_devices=1))
    result = server._execute(AdbCommands.MDNS_CHECK.invoke())

    assert AdbCommands.MDNS_CHECK.parse(result.output) is True


def test_mock_server_binary_version_output_matches_parser() -> None:
    server = MockAdbServer(state=MockAdbState(seed=810, initial_devices=1))
    result = server._execute(AdbCommands.GET_BINARY_VERSION.invoke())
    parsed = AdbCommands.GET_BINARY_VERSION.parse(result.output)

    assert parsed.version == ADB_BINARY_VERSION
    assert parsed.build_version == ADB_BINARY_BUILD_VERSION
    assert parsed.build_number == ADB_BINARY_BUILD_NUMBER
    assert str(parsed.path) == "/mock/adb"


def test_model_entrypoint_startup_mock_returns_outcome_without_emitting(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    paths = ApplicationPaths(
        application_dir=tmp_path,
        config_dir=tmp_path / "config",
        source_dir=APPLICATION_PATHS.source_dir,
        platform=APPLICATION_PATHS.platform,
    )
    model_entrypoint = ModelEntrypoint(use_mock_adb=True, paths=paths)
    emitted: list[tuple[CoreSignal[Any], object]] = []
    model_entrypoint._signal_bus.emit = lambda signal, payload: emitted.append(  # type: ignore[method-assign]
        (signal, payload)
    )

    outcome = model_entrypoint.startup()

    assert isinstance(outcome.adb_server, MockAdbServer)
    assert isinstance(outcome.adb_client, MockAdbClient)
    assert model_entrypoint.adb_server is None
    assert emitted == []
    assert outcome.devices
    assert outcome.devices[0].descriptor.manufacturer.strip()


@pytest.mark.parametrize(
    ("use_mock_adb", "environment_value"),
    [(True, None), (False, "true")],
    ids=["cli-option", "environment-override"],
)
def test_model_entrypoint_mock_startup_ignores_unsupported_real_adb_platform(
    *,
    use_mock_adb: bool,
    environment_value: str | None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    if environment_value is None:
        monkeypatch.delenv("AROW_USE_MOCK_ADB", raising=False)
    else:
        monkeypatch.setenv("AROW_USE_MOCK_ADB", environment_value)
    paths = ApplicationPaths(
        application_dir=tmp_path,
        config_dir=tmp_path / "config",
        source_dir=tmp_path / "src",
        platform="freebsd",
    )

    outcome = ModelEntrypoint(
        use_mock_adb=use_mock_adb,
        paths=paths,
    ).startup()

    assert isinstance(outcome.adb_server, MockAdbServer)
    assert isinstance(outcome.adb_client, MockAdbClient)
    assert outcome.adb_server.binary.path == paths.mock_adb_binary
    assert outcome.adb_client.binary.path == paths.mock_adb_binary
    assert outcome.adb_server._executor is not outcome.adb_client._executor


def test_mock_server_restart_preserves_devices_without_rediscovery() -> None:
    state = MockAdbState(seed=7, initial_devices=2)
    server = MockAdbServer(state=state)
    phone = Phone(server.list_connections()[0].connection)
    server.paired_devices.add(phone)

    server.restart()

    assert list(server.paired_devices) == [phone]


def test_mock_facades_own_executors_and_keep_histories_independent() -> None:
    state = MockAdbState(seed=813, initial_devices=1)
    binary = AdbBinary(path=APPLICATION_PATHS.mock_adb_binary)
    server = MockAdbServer(state=state, binary=binary)
    client = MockAdbClient(state=state, binary=binary)
    server_history_size = len(server.history)

    observations = client.list_connections()

    assert all(isinstance(item, AdbListedConnection) for item in observations)
    assert [item.connection.id for item in observations] == state._ordered_ids
    assert server._executor is not client._executor
    server_transport = server._executor.transport
    client_transport = client._executor.transport
    assert isinstance(server_transport, MockAdbTransport)
    assert isinstance(client_transport, MockAdbTransport)
    assert server_transport.state is state
    assert client_transport.state is state
    assert len(server.history) == server_history_size
    assert list(client.history.values())[-1][0] is AdbCommands.LIST_CONNECTIONS


def test_mock_notification_succeeds_through_public_client_api() -> None:
    state = MockAdbState(seed=811, initial_devices=1)
    server = MockAdbServer(state=state)
    client = MockAdbClient(state=state)
    connection = server.list_connections()[0].connection

    assert (
        client.send_notification(connection, "Private title", "Private message") is True
    )


def test_mock_rejects_unregistered_spec_with_known_argv() -> None:
    client = MockAdbClient(state=MockAdbState(seed=812, initial_devices=1))
    lookalike = AdbCommandSpec(
        name="UNREGISTERED_DEVICES_LOOKALIKE",
        description="Not the canonical devices specification",
        argv=AdbCommands.LIST_CONNECTIONS.argv,
        parser=AdbCommands.LIST_CONNECTIONS.parser,
        retry_policy=AdbRetryPolicy.DAEMON,
    )

    with pytest.raises(AdbClientException, match="Unsupported mock ADB client"):
        client._execute(lookalike.invoke())
