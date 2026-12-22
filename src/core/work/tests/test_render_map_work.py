"""Tests for render map core runtime work."""

from __future__ import annotations

import json
import pickle
from pathlib import Path
from typing import Any, Never, Self

import pytest

from core.entrypoint import ModelEntrypoint
from core.geo.reference_data import RailwayBundleError
from core.signals import (
    CoreSignal,
    CoreSignals,
    MapRenderedPayload,
    MapRenderFailedPayload,
    SimulationMapFileChangedPayload,
    SimulationRestoredPayload,
)
from core.simulation import Simulation
from core.tests.signal_test_helpers import seed_adb_startup_for_entrypoint
from core.work.render_map_work import (
    RenderMapError,
    RenderMapOutcome,
    RenderMapWork,
)


def _add_simulation(
    model_entrypoint: ModelEntrypoint, simulation_id: str
) -> Simulation:
    simulation = Simulation(id=simulation_id)
    model_entrypoint.restore_persisted_simulation(simulation)
    seed_adb_startup_for_entrypoint(model_entrypoint)
    model_entrypoint.emit_core_signal(
        CoreSignals.SIMULATION_RESTORED,
        SimulationRestoredPayload(
            simulation_id=simulation_id,
            device_id="device-1",
            device_name="Pixel",
        ),
    )
    restored = model_entrypoint.get_simulation(simulation_id)
    assert restored is not None
    return restored


def test_render_map_work_run_returns_outcome(
    monkeypatch: pytest.MonkeyPatch, log_records
) -> None:
    html_path = Path("/tmp/sim-1.html")

    class FakeRenderer:
        def to_html(self: Self, path: Path, prefix: str = "") -> Path:
            assert prefix == "sim-1"
            return html_path

    monkeypatch.setattr(
        "core.work.render_map_work.MapRenderer",
        lambda: FakeRenderer(),
    )

    outcome = RenderMapWork(
        simulation_id="sim-1",
        output_dir=Path("/app/simulations/sim-1/map"),
    ).run()

    assert outcome == RenderMapOutcome(simulation_id="sim-1", html_path=html_path)
    rendered_records = [
        record for record in log_records if record["message"] == "Map rendered"
    ]
    assert len(rendered_records) == 1
    assert rendered_records[0]["level"].name == "INFO"


def test_render_map_work_run_raises_render_map_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class BrokenRenderer:
        def to_html(self: Self, path: Path, prefix: str = "") -> Path:
            raise RuntimeError("boom")

    monkeypatch.setattr(
        "core.work.render_map_work.MapRenderer",
        lambda: BrokenRenderer(),
    )

    with pytest.raises(RenderMapError) as exc_info:
        RenderMapWork(
            simulation_id="sim-1",
            output_dir=Path("/app/simulations/sim-1/map"),
        ).run()

    assert exc_info.value.simulation_id == "sim-1"


def test_missing_bundle_error_survives_worker_transport(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Keep the affected simulation ID and repair message across process serialization."""

    def missing_bundle() -> Never:
        """Simulate a broken installation before any Folium output is written."""
        raise RailwayBundleError("Restore the packaged reference-v5-r2 directory.")

    monkeypatch.setattr("core.work.render_map_work.MapRenderer", missing_bundle)
    with pytest.raises(RenderMapError) as error:
        RenderMapWork(simulation_id="sim-1", output_dir=tmp_path).run()

    received = pickle.loads(pickle.dumps(error.value))
    assert received.simulation_id == "sim-1"
    assert str(received) == "Restore the packaged reference-v5-r2 directory."


def test_model_entrypoint_render_map_delegates_to_work(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected = RenderMapOutcome(
        simulation_id="sim-1", html_path=Path("/tmp/sim-1.html")
    )
    calls: list[tuple[str, Path]] = []

    class FakeWork:
        def __init__(self: Self, *, simulation_id: str, output_dir: Path) -> None:
            calls.append((simulation_id, output_dir))

        def run(self: Self) -> RenderMapOutcome:
            return expected

    monkeypatch.setattr("core.entrypoint.RenderMapWork", FakeWork)

    output_dir = Path("/app/simulations/sim-1/map")
    result = ModelEntrypoint.render_map("sim-1", output_dir)

    assert result == expected
    assert calls == [("sim-1", output_dir)]


def test_apply_main_thread_persists_before_map_rendered(tmp_path: Path) -> None:
    model_entrypoint = ModelEntrypoint(
        paths=ApplicationPaths(tmp_path, tmp_path / "config", tmp_path / "src", "linux")
    )
    simulation = _add_simulation(model_entrypoint, simulation_id="sim-1")
    emitted: list[object] = []
    html_path = tmp_path / "sim-1.html"

    def capture_map_file(payload: SimulationMapFileChangedPayload) -> None:
        emitted.append(payload)

    def capture_rendered(payload: MapRenderedPayload) -> None:
        metadata_path = tmp_path / "simulations" / "sim-1" / "simulation.json"
        persisted = json.loads(metadata_path.read_text(encoding="utf-8"))
        assert persisted["map_file"] == str(html_path)
        emitted.append(payload)

    model_entrypoint.signal_bus.subscribe(
        CoreSignals.SIMULATION_MAP_FILE_CHANGED, capture_map_file
    )
    model_entrypoint.signal_bus.subscribe(CoreSignals.MAP_RENDERED, capture_rendered)

    RenderMapWork.apply_main_thread(
        model_entrypoint,
        RenderMapOutcome(simulation_id="sim-1", html_path=html_path),
    )

    assert simulation.map_file == html_path
    assert emitted == [
        SimulationMapFileChangedPayload(simulation_id="sim-1", map_file_path=html_path),
        MapRenderedPayload(simulation_id="sim-1", html_path=html_path),
    ]


def test_apply_main_thread_skips_emit_when_simulation_missing(tmp_path: Path) -> None:
    model_entrypoint = ModelEntrypoint()
    emitted: list[tuple[CoreSignal[Any], object]] = []
    model_entrypoint.emit_core_signal = lambda signal, payload: emitted.append(  # type: ignore[method-assign]
        (signal, payload)
    )
    html_path = tmp_path / "sim-1.html"
    html_path.write_text("<html></html>", encoding="utf-8")

    RenderMapWork.apply_main_thread(
        model_entrypoint,
        RenderMapOutcome(simulation_id="sim-1", html_path=html_path),
    )

    assert emitted == []
    assert not html_path.exists()


def test_apply_main_thread_orphan_cleanup_swallows_oserror(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    model_entrypoint = ModelEntrypoint()
    emitted: list[tuple[CoreSignal[Any], object]] = []
    model_entrypoint.emit_core_signal = lambda signal, payload: emitted.append(  # type: ignore[method-assign]
        (signal, payload)
    )
    html_path = tmp_path / "sim-1.html"

    def _unlink_raises(self, missing_ok=False) -> None:  # type: ignore[no-untyped-def]
        raise OSError("permission denied")

    monkeypatch.setattr(Path, "unlink", _unlink_raises)

    RenderMapWork.apply_main_thread(
        model_entrypoint,
        RenderMapOutcome(simulation_id="sim-1", html_path=html_path),
    )

    assert emitted == []


def test_apply_failure_main_thread_clears_persists_then_emits(
    tmp_path: Path,
) -> None:
    model_entrypoint = ModelEntrypoint(
        paths=ApplicationPaths(tmp_path, tmp_path / "config", tmp_path / "src", "linux")
    )
    simulation = _add_simulation(model_entrypoint, simulation_id="sim-1")
    model_entrypoint.set_simulation_map_file("sim-1", tmp_path / "sim-1.html")
    emitted: list[MapRenderFailedPayload] = []

    def capture_failed(payload: MapRenderFailedPayload) -> None:
        metadata_path = tmp_path / "simulations" / "sim-1" / "simulation.json"
        persisted = json.loads(metadata_path.read_text(encoding="utf-8"))
        assert persisted["map_file"] is None
        emitted.append(payload)

    model_entrypoint.signal_bus.subscribe(CoreSignals.MAP_RENDER_FAILED, capture_failed)

    RenderMapWork.apply_failure_main_thread(
        model_entrypoint,
        RenderMapError(simulation_id="sim-1", reason="failed"),
    )

    assert simulation.map_file is None
    assert emitted == [MapRenderFailedPayload(simulation_id="sim-1", reason="failed")]


def test_apply_failure_main_thread_skips_emit_when_simulation_missing() -> None:
    model_entrypoint = ModelEntrypoint()
    emitted: list[tuple[CoreSignal[Any], object]] = []
    model_entrypoint.emit_core_signal = lambda signal, payload: emitted.append(  # type: ignore[method-assign]
        (signal, payload)
    )

    RenderMapWork.apply_failure_main_thread(
        model_entrypoint,
        RenderMapError(simulation_id="sim-1", reason="failed"),
    )

    assert emitted == []


def test_apply_failure_main_thread_falls_back_to_generic_error() -> None:
    model_entrypoint = ModelEntrypoint()
    emitted: list[tuple[CoreSignal[Any], object]] = []
    model_entrypoint.emit_core_signal = lambda signal, payload: emitted.append(  # type: ignore[method-assign]
        (signal, payload)
    )

    RenderMapWork.apply_failure_main_thread(model_entrypoint, RuntimeError("boom"))

    assert len(emitted) == 1
    assert emitted[0][0] == CoreSignals.ERROR_RAISED


from application_paths import ApplicationPaths
