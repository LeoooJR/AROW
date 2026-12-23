"""Offscreen screenshot tests for top bar block."""

from __future__ import annotations

from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from gui.blocks.top_bar import TopBar
from gui.tests.screenshot_helpers import capture_styled_widget_screenshot

pytestmark = pytest.mark.usefixtures("qapp")


@pytest.mark.screenshot
def test_top_bar_screenshot(qtbot: QtBot, tmp_path: Path) -> None:
    top_bar = TopBar()

    def _prepare(widget: TopBar) -> None:
        widget._update_palette_thumb_geometry()

    capture_styled_widget_screenshot(
        qtbot,
        widget=top_bar,
        tmp_path=tmp_path,
        filename="top_bar.png",
        width=960,
        height=120,
        prepare=_prepare,
    )
