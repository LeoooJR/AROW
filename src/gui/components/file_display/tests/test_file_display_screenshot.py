"""Offscreen screenshot tests for file display components."""

from __future__ import annotations

from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from gui.components.file_display import File
from gui.tests.screenshot_helpers import capture_styled_widget_screenshot

pytestmark = pytest.mark.usefixtures("qapp")


@pytest.mark.screenshot
def test_file_display_log_screenshot(qtbot: QtBot, tmp_path: Path) -> None:
    file_widget = File(
        None,
        "kilometer-marker_128450.log",
        "log",
        file_save=True,
        date_text="Last opened 2026-05-26",
    )
    capture_styled_widget_screenshot(
        qtbot,
        widget=file_widget,
        tmp_path=tmp_path,
        filename="file_display_log.png",
        width=420,
        height=120,
    )
