"""Offscreen screenshot tests for device selection block."""

from __future__ import annotations

from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from gui.blocks.device import DeviceSelectionBlock
from gui.tests.screenshot_helpers import capture_styled_widget_screenshot

pytestmark = pytest.mark.usefixtures("qapp")


@pytest.mark.screenshot
def test_device_selection_block_empty_screenshot(qtbot: QtBot, tmp_path: Path) -> None:
    block = DeviceSelectionBlock()
    capture_styled_widget_screenshot(
        qtbot,
        widget=block,
        tmp_path=tmp_path,
        filename="device_selection_block_empty.png",
        width=420,
        height=420,
    )


@pytest.mark.screenshot
def test_device_selection_block_seeded_screenshot(qtbot: QtBot, tmp_path: Path) -> None:
    block = DeviceSelectionBlock()
    block.add_list_items_placeholder()
    capture_styled_widget_screenshot(
        qtbot,
        widget=block,
        tmp_path=tmp_path,
        filename="device_selection_block_seeded.png",
        width=420,
        height=520,
    )
