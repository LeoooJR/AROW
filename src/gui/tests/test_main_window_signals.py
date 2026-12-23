"""Signal-forwarding tests for MainWindow view callbacks."""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast

from pytestqt.qtbot import QtBot

from gui.signals import signals
from gui.windows import MainWindow


def test_forward_devices_updated_emits_rebindings_without_info_log(
    qtbot: QtBot, log_records
) -> None:
    devices = [
        {"id": "device-1", "name": "Pixel 9", "os": "Android 15", "connections": []}
    ]
    rebindings = {"old-device-1": "device-1"}

    with qtbot.waitSignal(signals.DEVICE.DevicesUpdated) as blocker:
        MainWindow.forward_devices_updated(
            cast(MainWindow, object()), devices, rebindings
        )

    assert blocker.args == [devices, rebindings]
    assert not [
        record
        for record in log_records
        if record["function"] == "forward_devices_updated"
        and record["level"].name == "INFO"
    ]


def test_forward_devices_updated_defaults_rebindings_to_empty_dict(
    qtbot: QtBot,
) -> None:
    devices = [
        {"id": "device-1", "name": "Pixel 9", "os": "Android 15", "connections": []}
    ]

    with qtbot.waitSignal(signals.DEVICE.DevicesUpdated) as blocker:
        MainWindow.forward_devices_updated(cast(MainWindow, object()), devices)

    assert blocker.args == [devices, {}]


def test_cleared_selection_ignores_late_milestone_validation(qtbot: QtBot) -> None:
    window = cast(MainWindow, SimpleNamespace(_active_simulation_id="sim-1"))
    location = ("sim-1", 1, "001000", 1, 48.0, 2.0, "Milestone")
    with qtbot.waitSignal(signals.SIMULATION.SimulationLocationValidated):
        MainWindow.forward_simulation_location_validated(window, *location)

    with qtbot.assertNotEmitted(signals.DEVICE.RemoveActiveDeviceSucceeded):
        MainWindow.forward_active_device_cleared(window, "device-1")

    with qtbot.assertNotEmitted(signals.SIMULATION.SimulationLocationValidated):
        MainWindow.forward_simulation_location_validated(window, *location)
