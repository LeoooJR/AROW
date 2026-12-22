"""Offscreen screenshot tests for media components."""

from __future__ import annotations

from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from gui.components.media import SVG, Image
from gui.constants.icons import GenericIcons, icon_qt_path
from gui.tests.screenshot_helpers import capture_styled_widget_screenshot

pytestmark = pytest.mark.usefixtures("qapp")

_LOGO_PATH = Path(__file__).resolve().parents[4] / "statics" / "logo.png"


@pytest.mark.screenshot
def test_svg_device_icon_screenshot(qtbot: QtBot, tmp_path: Path) -> None:
    svg = SVG(icon_qt_path(GenericIcons.DEVICE))
    svg.setFixedSize(64, 64)
    capture_styled_widget_screenshot(
        qtbot,
        widget=svg,
        tmp_path=tmp_path,
        filename="svg_device_icon.png",
        width=160,
        height=160,
    )


@pytest.mark.screenshot
def test_image_logo_screenshot(qtbot: QtBot, tmp_path: Path) -> None:
    image = Image(None, str(_LOGO_PATH))
    image.setFixedSize(96, 96)
    capture_styled_widget_screenshot(
        qtbot,
        widget=image,
        tmp_path=tmp_path,
        filename="image_logo.png",
        width=180,
        height=180,
    )
