"""
Map-oriented orchestration (Folium / geo / location UI).

Heavy map rendering runs in a worker process via AsyncRunner; completion is
applied on the main thread and forwarded to the view.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import TYPE_CHECKING, Self

from PySide6.QtCore import Slot

from controller.domains.app_sub_controller import AppSubController
from controller.runner import JobHandler
from core.signals import (
    CoreSignals,
    MapRenderedPayload,
    MapRenderFailedPayload,
    SimulationDeletedPayload,
    SimulationLocationRejectedPayload,
    SimulationLocationValidatedPayload,
    SimulationLocationValidationRequestedPayload,
)
from gui.signals import signals
from logger import logger

if TYPE_CHECKING:
    from controller.orchestration.app_controller import AppController


class MapSubController(AppSubController):
    """Subcontroller for map flows; does not own an AsyncRunner."""

    def __init__(self: Self, app: AppController) -> None:
        """Initialize map orchestration for an application controller."""
        super().__init__(app)
        self._render_jobs_by_simulation_id: dict[str, JobHandler] = (
            {}
        )  # Mapping of simulation to job handler

    def _simulation_exists_preflight(
        self: Self, simulation_id: str
    ) -> Callable[[], bool]:
        """Return a preflight gate that confirms the simulation still exists."""

        def _preflight() -> bool:
            """Skip marker validation if the simulation was deleted while the job was queued."""
            if self.model_entrypoint.get_simulation(simulation_id) is None:
                logger.debug(
                    "Map operation skipped because the simulation was not found",
                    simulation_id=simulation_id,
                )
                return False
            return True

        return _preflight

    def connect_view_signals(self: Self) -> None:
        """Connect map-relevant :data:`gui.signals.signals` when map UI is ready."""
        signals.UI.RenderMapRequested.connect(self._on_render_map_requested)
        signals.SIMULATION.SimulationLocationRequested.connect(
            self._on_simulation_location_requested
        )

    def connect_model_signals(self: Self) -> None:
        """Subscribe to map-relevant :class:`CoreSignals` values when needed."""
        self.model_entrypoint.signal_bus.subscribe(
            CoreSignals.MAP_RENDERED, self._on_map_rendered
        )
        self.model_entrypoint.signal_bus.subscribe(
            CoreSignals.MAP_RENDER_FAILED, self._on_map_render_failed
        )
        self.model_entrypoint.signal_bus.subscribe(
            CoreSignals.SIMULATION_DELETED,
            self._on_simulation_deleted,
        )
        self.model_entrypoint.signal_bus.subscribe(
            CoreSignals.SIMULATION_EVICTED,
            self._on_simulation_evicted,
        )
        self.model_entrypoint.signal_bus.subscribe(
            CoreSignals.SIMULATION_LOCATION_VALIDATION_REQUESTED,
            self._on_simulation_location_validation_requested,
        )
        self.model_entrypoint.signal_bus.subscribe(
            CoreSignals.SIMULATION_LOCATION_VALIDATED,
            self._on_simulation_location_validated,
        )
        self.model_entrypoint.signal_bus.subscribe(
            CoreSignals.SIMULATION_LOCATION_REJECTED,
            self._on_simulation_location_rejected,
        )

    @Slot(str)
    def _on_render_map_requested(self: Self, simulation_id: str) -> None:
        """Submit map rendering to a worker process."""
        logger.debug(
            "Map render requested",
            simulation_id=simulation_id,
        )
        simulation_preflight = self._simulation_exists_preflight(simulation_id)
        if self.model_entrypoint.is_map_rendered_for_simulation(simulation_id):
            if not simulation_preflight():
                return
            html_path = self.model_entrypoint.get_map_file_for_simulation(simulation_id)
            if html_path is None:
                logger.error(
                    "Cached map path is unavailable",
                    simulation_id=simulation_id,
                )
                return
            self.view.forward_map_rendered(
                simulation_id,
                html_path,
            )
        else:
            output_dir = self.model_entrypoint.simulation_map_output_dir(simulation_id)
            handle = self._app._submit_model_entrypoint_async_call(
                name="render_map",
                fn=self.model_entrypoint.render_map,
                args=(simulation_id, output_dir),
                description="Render Folium map HTML for simulation",
                job_type="process",
                coalesce_key=f"render_map:{simulation_id}",
                preflight=simulation_preflight,
                on_completed=self.model_entrypoint.apply_result,
                on_failed=self.model_entrypoint.apply_failure,
            )
            if handle is not None:
                self._render_jobs_by_simulation_id[simulation_id] = handle
                self._bind_render_job_lifecycle(simulation_id, handle)

    @Slot(str, object, str, object, float, float)
    def _on_simulation_location_requested(
        self: Self,
        simulation_id: str,
        position_m: int,
        line_code: str,
        line_troncon: int,
        latitude: float,
        longitude: float,
    ) -> None:
        """Validate a map milestone selection for the given simulation."""
        logger.debug(
            "Simulation location validation queued",
            simulation_id=simulation_id,
            position_m=position_m,
            line_code=line_code,
            line_troncon=line_troncon,
            latitude=latitude,
            longitude=longitude,
        )
        self._submit_simulation_location_validation(
            simulation_id=simulation_id,
            position_m=position_m,
            line_code=line_code,
            line_troncon=line_troncon,
            latitude=latitude,
            longitude=longitude,
        )

    def _on_simulation_location_validation_requested(
        self: Self, payload: SimulationLocationValidationRequestedPayload
    ) -> None:
        """Submit async validation when the model requests restored-marker revalidation."""
        logger.debug(
            "Persisted simulation location revalidation queued",
            simulation_id=payload.simulation_id,
            position_m=payload.position_m,
            line=f"{payload.line_code}-{payload.line_troncon}",
            lat=payload.lat,
            lon=payload.lon,
        )
        self._submit_simulation_location_validation(
            simulation_id=payload.simulation_id,
            position_m=payload.position_m,
            line_code=payload.line_code,
            line_troncon=payload.line_troncon,
            latitude=payload.lat,
            longitude=payload.lon,
        )

    def _submit_simulation_location_validation(
        self: Self,
        *,
        simulation_id: str,
        position_m: int,
        line_code: str,
        line_troncon: int,
        latitude: float,
        longitude: float,
    ) -> None:
        """Shared AsyncRunner submission for map and restored-marker validation."""
        self._app._submit_model_entrypoint_async_call(
            name="validate_simulation_marker_location",
            fn=self.model_entrypoint.validate_simulation_marker_location,
            args=(
                simulation_id,
                position_m,
                line_code,
                line_troncon,
                latitude,
                longitude,
            ),
            description="Validate map milestone location for simulation",
            job_type="thread",
            coalesce_key=f"validate_simulation_marker_location:{simulation_id}",
            preflight=self._simulation_exists_preflight(simulation_id),
            on_completed=self.model_entrypoint.apply_result,
            on_failed=self.model_entrypoint.apply_failure,
        )

    def _on_simulation_location_validated(
        self: Self, payload: SimulationLocationValidatedPayload
    ) -> None:
        """Forward validated simulation location to the map view."""
        logger.debug(
            "Simulation location validation forwarded",
            simulation_id=payload.simulation_id,
            position_m=payload.position_m,
            line=f"{payload.line_code}-{payload.line_troncon}",
            lat=payload.lat,
            lon=payload.lon,
        )
        self.view.forward_simulation_location_validated(
            simulation_id=payload.simulation_id,
            position_m=payload.position_m,
            line_code=payload.line_code,
            line_troncon=payload.line_troncon,
            lat=payload.lat,
            lon=payload.lon,
            label=payload.label,
        )

    def _on_simulation_location_rejected(
        self: Self, payload: SimulationLocationRejectedPayload
    ) -> None:
        """Send the rejected marker identity so the view can ignore obsolete validation."""
        self.view.forward_simulation_location_rejected(
            simulation_id=payload.simulation_id,
            position_m=payload.position_m,
            line_code=payload.line_code,
            line_troncon=payload.line_troncon,
            lat=payload.lat,
            lon=payload.lon,
            reason=payload.reason,
        )

    def _clear_render_job_if_current(
        self: Self, simulation_id: str, job_id: str | None
    ) -> None:
        """Remove a tracked render job only when it still matches the given job id."""
        handle = self._render_jobs_by_simulation_id.get(simulation_id)
        if handle is None or job_id is None or handle.job_id != job_id:
            return
        self._render_jobs_by_simulation_id.pop(simulation_id, None)

    def _bind_render_job_lifecycle(
        self: Self, simulation_id: str, handle: JobHandler
    ) -> None:
        """Clear only this render handle when its runner job reaches a terminal state."""
        handle_signals = self._app.runner.bind_handle_signals(handle)
        handle_signals.Completed.connect(
            partial(
                self._on_render_job_finished,
                simulation_id,
                handle.job_id,
            )
        )
        handle_signals.Failed.connect(
            partial(
                self._on_render_job_finished,
                simulation_id,
                handle.job_id,
            )
        )
        handle_signals.Cancelled.connect(
            partial(
                self._on_render_job_cancelled,
                simulation_id,
                handle.job_id,
            )
        )

    @Slot(str, str, object)
    def _on_render_job_finished(
        self: Self, simulation_id: str, job_id: str, _result_or_error: object
    ) -> None:
        """Release the handle only if that render still owns its simulation key."""
        self._clear_render_job_if_current(simulation_id, job_id)

    @Slot(str, str)
    def _on_render_job_cancelled(self: Self, simulation_id: str, job_id: str) -> None:
        """Let later requests render again after cancellation releases the current handle."""
        self._clear_render_job_if_current(simulation_id, job_id)

    def _on_map_rendered(self: Self, payload: MapRenderedPayload) -> None:
        """Deliver a finished map along with its owner so the view can reject stale results."""
        self.view.forward_map_rendered(
            payload.simulation_id,
            payload.html_path,
        )

    def _on_map_render_failed(self: Self, payload: MapRenderFailedPayload) -> None:
        """Route render failures to the affected simulation's placeholder."""
        self.view.forward_map_render_failed(payload.simulation_id, payload.reason)

    def _on_simulation_deleted(self: Self, payload: SimulationDeletedPayload) -> None:
        """Cancel pending map work when its owning simulation disappears."""
        simulation_id = payload.simulation_id
        handle = self._render_jobs_by_simulation_id.pop(simulation_id, None)
        if handle is not None:
            logger.debug(
                "In-flight map render cancelled after simulation deletion",
                simulation_id=simulation_id,
                job_id=handle.job_id,
            )
            self._app.runner.cancel(handle.job_id)
        self.view.forward_simulation_deleted(simulation_id)

    def _on_simulation_evicted(self: Self, payload: SimulationDeletedPayload) -> None:
        # A render already running is allowed to deliver its outcome so the
        # model can discard the file it wrote after eviction.
        """Remove the evicted save's presentation from the same view as explicit deletions."""
        self.view.forward_simulation_deleted(payload.simulation_id)
