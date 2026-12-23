"""Offscreen screenshot tests for activity log block."""

from __future__ import annotations

from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from gui.blocks.activity import ActivityLogBlock
from gui.tests.screenshot_helpers import capture_styled_widget_screenshot

pytestmark = pytest.mark.usefixtures("qapp")


@pytest.mark.screenshot
def test_activity_log_block_empty_screenshot(qtbot: QtBot, tmp_path: Path) -> None:
    block = ActivityLogBlock()
    capture_styled_widget_screenshot(
        qtbot,
        widget=block,
        tmp_path=tmp_path,
        filename="activity_log_block_empty.png",
        width=520,
        height=360,
        grab_root=True,
    )
