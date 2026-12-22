"""Offscreen screenshot tests for map block."""

from __future__ import annotations

from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from gui.blocks.map import MapBlock
from gui.tests.screenshot_helpers import capture_styled_widget_screenshot

pytestmark = pytest.mark.usefixtures("qapp")


@pytest.mark.screenshot
def test_map_block_device_required_placeholder_screenshot(
    qtbot: QtBot, tmp_path: Path
) -> None:
    block = MapBlock()
    capture_styled_widget_screenshot(
        qtbot,
        widget=block,
        tmp_path=tmp_path,
        filename="map_block_device_required_placeholder.png",
        width=720,
        height=520,
    )


@pytest.mark.screenshot
def test_map_block_map_loading_placeholder_screenshot(
    qtbot: QtBot, tmp_path: Path
) -> None:
    block = MapBlock()
    block.show_map_loading_placeholder()
    capture_styled_widget_screenshot(
        qtbot,
        widget=block,
        tmp_path=tmp_path,
        filename="map_block_map_loading_placeholder.png",
        width=720,
        height=520,
    )


@pytest.mark.screenshot
def test_map_block_map_render_failed_placeholder_screenshot(
    qtbot: QtBot, tmp_path: Path
) -> None:
    block = MapBlock()
    block.show_map_render_failed_placeholder()
    capture_styled_widget_screenshot(
        qtbot,
        widget=block,
        tmp_path=tmp_path,
        filename="map_block_map_render_failed_placeholder.png",
        width=720,
        height=520,
    )
