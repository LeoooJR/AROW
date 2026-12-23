"""Tests for map block placeholder and helper behavior."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QAbstractAnimation, QSequentialAnimationGroup, QUrl
from PySide6.QtWebEngineCore import QWebEngineSettings
from pytestqt.qtbot import QtBot

from gui.blocks.map.map import (
    _INVALIDATE_LEAFLET_MAPS_JS,
    Bridge,
    Canvas,
    MapBlock,
)
from gui.signals import signals

pytestmark = pytest.mark.usefixtures("qapp")


def test_canvas_configures_local_folium_support_and_refreshes_leaflet_on_load(
    monkeypatch: pytest.MonkeyPatch, qtbot: QtBot
) -> None:
    canvas = Canvas()
    qtbot.addWidget(canvas)
    web_settings = canvas.settings()
    page = MagicMock()
    monkeypatch.setattr(canvas, "page", lambda: page)

    assert web_settings.testAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled)
    assert web_settings.testAttribute(
        QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls
    )
    assert web_settings.testAttribute(
        QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls
    )

    canvas._on_load_finished(True)
    page.runJavaScript.assert_called_once_with(_INVALIDATE_LEAFLET_MAPS_JS)

    canvas._on_load_finished(False)
    page.runJavaScript.assert_called_once()
    assert not canvas._leaflet_page_ready


def test_canvas_load_resets_leaflet_ready_flag(
    monkeypatch: pytest.MonkeyPatch, qtbot: QtBot
) -> None:
    canvas = Canvas()
    qtbot.addWidget(canvas)
    canvas._leaflet_page_ready = True

    def super_load(_self, _url: QUrl) -> None:
        assert not canvas._leaflet_page_ready

    monkeypatch.setattr("gui.blocks.map.map.QWebEngineView.load", super_load)

    canvas.load(QUrl.fromLocalFile("/tmp/map.html"))


def test_map_block_shows_loading_placeholder(qtbot: QtBot) -> None:
    block = MapBlock()
    qtbot.addWidget(block)

    block.show_map_loading_placeholder()

    assert block.placeholder.currentWidget() is block.ui.map_loading_placeholder


def test_map_block_initial_state_shows_device_required_placeholder(
    qtbot: QtBot,
) -> None:
    block = MapBlock()
    qtbot.addWidget(block)

    placeholder = block.ui.device_required_placeholder

    assert block.placeholder.currentWidget() is placeholder
    assert placeholder.layout().itemAt(1).widget() is placeholder.ui.glyph
    assert placeholder.layout().itemAt(2).widget() is placeholder.ui.title_label
    assert placeholder.layout().itemAt(3).widget() is placeholder.ui.description_label
    assert (
        placeholder.layout().itemAt(4).widget()
        is placeholder.ui.open_device_list_button
    )
    assert placeholder.ui.title_label.text() == "Choose a device to open the map"
    assert (
        placeholder.ui.description_label.text()
        == "The map becomes available after an Android device is linked and selected."
    )
    assert placeholder.ui.open_device_list_button.text().strip() == "Open device list"


def test_map_block_device_required_placeholder_resizes_without_overlap(
    qtbot: QtBot,
) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()

    placeholder = block.ui.device_required_placeholder

    for width in (900, 680, 560, 460):
        block.resize(width, 560)
        qtbot.wait(0)

        assert not placeholder.ui.glyph.geometry().intersects(
            placeholder.ui.title_label.geometry()
        )
        assert not placeholder.ui.glyph.geometry().intersects(
            placeholder.ui.description_label.geometry()
        )
        assert not placeholder.ui.glyph.geometry().intersects(
            placeholder.ui.open_device_list_button.geometry()
        )


def test_map_block_open_device_list_cta_shows_left_panels(qtbot: QtBot) -> None:
    block = MapBlock()
    qtbot.addWidget(block)

    with qtbot.waitSignal(signals.UI.DisplayLeftPanelsRequested):
        block.ui.device_required_placeholder.ui.open_device_list_button.click()


def test_map_block_placeholder_helper_animation_starts(qtbot: QtBot) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()

    signals.UI.MapTabActivated.emit()
    qtbot.wait(0)

    assert block._placeholder_helper_anim is not None
    assert block._placeholder_helper_anim.state() == QAbstractAnimation.State.Running


def test_map_block_placeholder_helper_animation_is_delegated(
    monkeypatch: pytest.MonkeyPatch, qtbot: QtBot
) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()
    calls = []

    def fake_play_helper_animation(
        previous_animation: QSequentialAnimationGroup | None,
    ) -> QSequentialAnimationGroup | None:
        """Track ownership of the current animation without creating a Qt timer."""
        calls.append(previous_animation)
        return previous_animation

    monkeypatch.setattr(
        block.ui.device_required_placeholder,
        "play_helper_animation",
        fake_play_helper_animation,
    )

    signals.UI.MapTabActivated.emit()

    assert calls == [None]


def test_map_block_connection_succeeded_updates_placeholder_and_animates(
    qtbot: QtBot,
) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()

    signals.DEVICE.DeviceSelectionSucceeded.emit("sim-1", "d1", "Phone")
    qtbot.wait(0)

    assert block.placeholder.currentWidget() is block.ui.map_loading_placeholder
    assert block._pending_render_simulation_id == "sim-1"
    assert block._placeholder_helper_anim is not None
    assert block._placeholder_helper_anim.state() == QAbstractAnimation.State.Running


def test_map_block_load_map_html_from_path_shows_canvas_and_loads_local_file(
    monkeypatch: pytest.MonkeyPatch, qtbot: QtBot, tmp_path: Path
) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()

    html_path = tmp_path / "sim-1.html"
    html_path.write_text("<html></html>", encoding="utf-8")
    load = MagicMock()
    monkeypatch.setattr(block.ui.canvas, "load", load)
    show_map_canvas = MagicMock()
    monkeypatch.setattr(block, "show_map_canvas", show_map_canvas)

    block._load_map_html_from_path("sim-1", html_path)
    qtbot.waitUntil(lambda: load.call_count == 1, timeout=1000)

    show_map_canvas.assert_called_once_with()
    load.assert_called_once()
    loaded_url = load.call_args.args[0]
    assert loaded_url.toLocalFile() == str(html_path.resolve())


def test_map_block_load_map_html_from_path_noops_when_rendered_file_is_missing(
    monkeypatch: pytest.MonkeyPatch, qtbot: QtBot, tmp_path: Path
) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()

    missing_path = tmp_path / "missing.html"
    load = MagicMock()
    monkeypatch.setattr(block.ui.canvas, "load", load)
    show_map_canvas = MagicMock()
    monkeypatch.setattr(block, "show_map_canvas", show_map_canvas)

    block._load_map_html_from_path("sim-1", missing_path)

    show_map_canvas.assert_not_called()
    load.assert_not_called()


def test_map_block_device_selection_success_requests_render_only(
    monkeypatch: pytest.MonkeyPatch, qtbot: QtBot
) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()
    events: list[tuple[str, str]] = []

    def capture_render(simulation_id: str) -> None:
        events.append(("render", simulation_id))

    signals.UI.RenderMapRequested.connect(capture_render)
    try:
        block._on_device_selection_succeeded("sim-1", "d1", "Phone")
    finally:
        signals.UI.RenderMapRequested.disconnect(capture_render)

    assert block.placeholder.currentWidget() is block.ui.map_loading_placeholder
    assert block._pending_render_simulation_id == "sim-1"
    assert events == [("render", "sim-1")]


def test_map_block_map_rendered_slot_loads_html_from_path(
    monkeypatch: pytest.MonkeyPatch, qtbot: QtBot, tmp_path: Path
) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()

    html_path = tmp_path / "sim-1.html"
    html_path.write_text("<html></html>", encoding="utf-8")
    load = MagicMock()
    monkeypatch.setattr(block.ui.canvas, "load", load)
    show_map_canvas = MagicMock()
    monkeypatch.setattr(block, "show_map_canvas", show_map_canvas)
    block._pending_render_simulation_id = "sim-1"

    block._on_map_rendered("sim-1", html_path)
    qtbot.waitUntil(lambda: load.call_count == 1, timeout=1000)

    show_map_canvas.assert_called_once_with()
    load.assert_called_once()
    loaded_url = load.call_args.args[0]
    assert loaded_url.toLocalFile() == str(html_path.resolve())


def test_map_block_map_render_failed_shows_failure_placeholder(
    monkeypatch: pytest.MonkeyPatch, qtbot: QtBot
) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()
    block.show_map_loading_placeholder()
    block._pending_render_simulation_id = "sim-1"
    load = MagicMock()
    monkeypatch.setattr(block.ui.canvas, "load", load)

    block._on_map_render_failed("sim-1", "render failed")

    assert block.placeholder.currentWidget() is block.ui.map_render_failed_placeholder
    assert block.ui.placeholder.isVisible()
    assert not block.ui.canvas.isVisible()
    assert block._pending_render_simulation_id is None
    load.assert_not_called()


def test_map_block_stale_map_rendered_completion_is_ignored(
    monkeypatch: pytest.MonkeyPatch, qtbot: QtBot, tmp_path: Path
) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()
    block.show_map_loading_placeholder()
    block._pending_render_simulation_id = "sim-2"

    html_path = tmp_path / "sim-1.html"
    html_path.write_text("<html></html>", encoding="utf-8")
    load = MagicMock()
    monkeypatch.setattr(block.ui.canvas, "load", load)
    show_map_canvas = MagicMock()
    monkeypatch.setattr(block, "show_map_canvas", show_map_canvas)

    block._on_map_rendered("sim-1", html_path)
    qtbot.wait(50)

    show_map_canvas.assert_not_called()
    load.assert_not_called()
    assert block.placeholder.currentWidget() is block.ui.map_loading_placeholder
    assert block._pending_render_simulation_id == "sim-2"


def test_map_block_stale_map_render_failed_completion_is_ignored(qtbot: QtBot) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()
    block.show_map_loading_placeholder()
    block._pending_render_simulation_id = "sim-2"

    block._on_map_render_failed("sim-1", "render failed")

    assert block.placeholder.currentWidget() is block.ui.map_loading_placeholder
    assert block._pending_render_simulation_id == "sim-2"


def test_map_block_device_selection_failed_starts_helper_animation(
    qtbot: QtBot,
) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()

    signals.DEVICE.DeviceSelectionFailed.emit("d1", "Phone")
    qtbot.wait(0)

    assert block._placeholder_helper_anim is not None
    assert block._placeholder_helper_anim.state() == QAbstractAnimation.State.Running


def test_map_block_active_device_removed_resets_placeholder_and_animates(
    qtbot: QtBot,
) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()

    block.show_map_loading_placeholder()
    block._active_simulation_id = "sim-1"
    block._pending_render_simulation_id = "sim-1"

    signals.DEVICE.ActiveDeviceCleared.emit("d1")
    qtbot.wait(0)

    assert block.placeholder.currentWidget() is block.ui.device_required_placeholder
    assert block._pending_render_simulation_id is None
    assert block._active_simulation_id is None
    assert block._placeholder_helper_anim is not None
    assert block._placeholder_helper_anim.state() == QAbstractAnimation.State.Running


def test_map_block_simulation_deleted_resets_active_simulation(qtbot: QtBot) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()
    block.show_map_canvas()
    block._active_simulation_id = "sim-1"
    block._pending_render_simulation_id = None

    signals.SIMULATION.SimulationDeleted.emit("sim-1")
    qtbot.wait(0)

    assert block.placeholder.currentWidget() is block.ui.device_required_placeholder
    assert block.ui.placeholder.isVisible()
    assert not block.ui.canvas.isVisible()
    assert block._active_simulation_id is None
    assert block._pending_render_simulation_id is None


def test_map_block_simulation_deleted_resets_pending_render(qtbot: QtBot) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()
    block.show_map_loading_placeholder()
    block._active_simulation_id = "sim-1"
    block._pending_render_simulation_id = "sim-1"

    signals.SIMULATION.SimulationDeleted.emit("sim-1")
    qtbot.wait(0)

    assert block.placeholder.currentWidget() is block.ui.device_required_placeholder
    assert block._active_simulation_id is None
    assert block._pending_render_simulation_id is None


def test_map_block_simulation_deleted_ignores_other_simulation(qtbot: QtBot) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()
    block.show_map_loading_placeholder()
    block._active_simulation_id = "sim-2"
    block._pending_render_simulation_id = "sim-2"

    signals.SIMULATION.SimulationDeleted.emit("sim-1")
    qtbot.wait(0)

    assert block.placeholder.currentWidget() is block.ui.map_loading_placeholder
    assert block._active_simulation_id == "sim-2"
    assert block._pending_render_simulation_id == "sim-2"


def test_map_block_authentification_failed_starts_helper_animation(
    qtbot: QtBot,
) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()

    signals.DEVICE.AuthentificationFailed.emit("err", 1, "detail")
    qtbot.wait(0)

    assert block._placeholder_helper_anim is not None
    assert block._placeholder_helper_anim.state() == QAbstractAnimation.State.Running


def test_map_block_placeholder_helper_animation_noops_when_canvas_visible(
    qtbot: QtBot,
) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block.show()
    block.canvas.setVisible(True)
    block.placeholder.setVisible(False)

    signals.UI.MapTabActivated.emit()
    qtbot.wait(0)

    assert block._placeholder_helper_anim is None


def test_location_set_coordinates_preserves_title_labels(qtbot: QtBot) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    location = block.ui.coordinates.spoofed_location_widget
    latitude_title = location.ui.latitude_label.text()
    longitude_title = location.ui.longitude_label.text()

    location.set_coordinates(48.885333, 2.363530)
    location.clear_coordinates()

    assert location.ui.latitude_label.text() == latitude_title
    assert location.ui.longitude_label.text() == longitude_title
    assert location.ui.latitude_value_label.text() == location.texts.empty_value
    assert location.ui.longitude_value_label.text() == location.texts.empty_value


def test_bridge_parses_exact_marker_identity() -> None:
    bridge = Bridge()
    received: list[tuple[int, str, int, float, float]] = []
    bridge.markerClicked.connect(
        lambda position_m, line_code, line_troncon, latitude, longitude: received.append(
            (position_m, line_code, line_troncon, latitude, longitude)
        )
    )

    bridge.onMarkerClicked("499752", "001000", "1", 48.885333, 2.363530)

    assert received == [(499752, "001000", 1, 48.885333, 2.363530)]


def test_canvas_logs_marker_selection_as_user_intent(qtbot: QtBot, log_records) -> None:
    canvas = Canvas()
    qtbot.addWidget(canvas)

    canvas._on_marker_clicked(1000, "001000", 2, 48.885333, 2.363530)

    record = log_records[-1]
    assert record["level"].name == "INFO"
    assert record["message"] == "Simulation location selected"
    assert record["extra"] == {
        "position_m": 1000,
        "line_code": "001000",
        "line_troncon": 2,
        "latitude": 48.885333,
        "longitude": 2.363530,
    }


def test_bridge_rejects_noncanonical_line_code() -> None:
    bridge = Bridge()
    received: list[tuple[int, str, int, float, float]] = []
    bridge.markerClicked.connect(
        lambda position_m, line_code, line_troncon, latitude, longitude: received.append(
            (position_m, line_code, line_troncon, latitude, longitude)
        )
    )

    bridge.onMarkerClicked("1", " ABC ", "2", 48.0, 2.0)

    assert received == []


def test_map_block_simulation_location_validated_updates_simulated_row(
    qtbot: QtBot,
) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block._active_simulation_id = "sim-1"

    signals.SIMULATION.SimulationLocationValidated.emit(
        "sim-1",
        1,
        "001000",
        1,
        48.88533318609319,
        2.363530409238113,
        "001+000",
    )
    qtbot.wait(0)

    simulated = block.ui.coordinates.spoofed_location_widget
    assert simulated.ui.latitude_value_label.text() == str(48.88533318609319)
    assert simulated.ui.longitude_value_label.text() == str(2.363530409238113)


def test_map_block_simulation_location_validated_ignores_stale_simulation_id(
    qtbot: QtBot,
) -> None:
    block = MapBlock()
    qtbot.addWidget(block)
    block._active_simulation_id = "sim-1"
    simulated = block.ui.coordinates.spoofed_location_widget

    signals.SIMULATION.SimulationLocationValidated.emit(
        "sim-2",
        1,
        "001000",
        1,
        48.88533318609319,
        2.363530409238113,
        "001+000",
    )
    qtbot.wait(0)

    assert simulated.ui.latitude_value_label.text() == simulated.texts.empty_value
    assert simulated.ui.longitude_value_label.text() == simulated.texts.empty_value
