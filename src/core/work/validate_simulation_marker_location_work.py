"""
Map milestone validation on a worker thread; core-bus emit on the Qt main thread.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Self, cast

from arow_contract.domain import MilestoneId, RailwaySectionId

from core.entrypoint_protocol import CoreSignalEmitter, SimulationMutationEntrypoint
from core.geo.reference_data import find_milestone
from core.signals import (
    CoreSignals,
    SimulationLocationRejectedPayload,
    SimulationLocationValidatedPayload,
)
from core.work.core_runtime_work import CoreRuntimeWork, CoreRuntimeWorkOutcome
from logger import logger


@dataclass(frozen=True, slots=True)
class ValidateSimulationMarkerLocationOutcome(CoreRuntimeWorkOutcome):
    """Result of :meth:`ValidateSimulationMarkerLocationWork.run` (worker thread)."""

    validated: SimulationLocationValidatedPayload | None = None
    rejected: SimulationLocationRejectedPayload | None = None

    def __post_init__(self: Self) -> None:
        """Ensure each validation outcome can be applied as exactly one decision."""
        if (self.validated is None) == (self.rejected is None):
            raise ValueError(
                "ValidateSimulationMarkerLocationOutcome requires exactly one of "
                "validated or rejected payload"
            )


def _rejected_payload(
    *,
    simulation_id: str,
    position_m: int,
    line_code: str,
    line_troncon: int,
    latitude: float,
    longitude: float,
    reason: str,
) -> ValidateSimulationMarkerLocationOutcome:
    """Return a typed rejected outcome for validation or parse failures."""
    return ValidateSimulationMarkerLocationOutcome(
        rejected=SimulationLocationRejectedPayload(
            simulation_id=simulation_id,
            position_m=position_m,
            line_code=line_code,
            line_troncon=line_troncon,
            lat=latitude,
            lon=longitude,
            reason=reason,
        ),
    )


class ValidateSimulationMarkerLocationWork(
    CoreRuntimeWork[ValidateSimulationMarkerLocationOutcome]
):
    """
    Blocking geo validation on a worker thread; apply emits location validated/rejected.
    """

    def __init__(
        self: Self,
        *,
        simulation_id: str,
        position_m: int,
        line_code: str,
        line_troncon: int,
        latitude: float,
        longitude: float,
    ) -> None:
        """Initialize marker-validation work.

        Args:
            simulation_id: Simulation that owns the selected marker.
            position_m: Selected position in integer metres.
            line_code: Selected six-digit railway code.
            line_troncon: Selected railway segment number.
            latitude: Selected WGS84 latitude.
            longitude: Selected WGS84 longitude.
        """
        self._simulation_id = simulation_id
        self._position_m = position_m
        self._line_code = line_code
        self._line_troncon = line_troncon
        self._latitude = latitude
        self._longitude = longitude

    def run(self: Self) -> ValidateSimulationMarkerLocationOutcome:
        """
        Validate a map milestone against referentiel datasets (AsyncRunner worker thread).

        Returns:
            ValidateSimulationMarkerLocationOutcome: Validated or rejected payload for
            :meth:`apply_main_thread`; validation failures are outcomes, not exceptions.

        Raises:
            Exception: Unexpected failures propagate to AsyncRunner.
        """
        identity = MilestoneId(
            RailwaySectionId(self._line_code, self._line_troncon), self._position_m
        )
        point = find_milestone(identity)
        if point is None:
            return _rejected_payload(
                simulation_id=self._simulation_id,
                position_m=self._position_m,
                line_code=self._line_code,
                line_troncon=self._line_troncon,
                latitude=self._latitude,
                longitude=self._longitude,
                reason=f"No recorded PK for {identity.value}",
            )
        return ValidateSimulationMarkerLocationOutcome(
            validated=SimulationLocationValidatedPayload(
                simulation_id=self._simulation_id,
                lat=point.coordinates.latitude,
                lon=point.coordinates.longitude,
                position_m=point.position_meters,
                line_code=point.line_code,
                line_troncon=point.section_rank,
                label=point.label,
            )
        )

    @staticmethod
    def apply_main_thread(
        model_entrypoint: CoreSignalEmitter,
        outcome: ValidateSimulationMarkerLocationOutcome,
    ) -> None:
        """Apply and emit a validated or rejected marker result.

        Args:
            model_entrypoint: Main-thread simulation mutation boundary.
            outcome: Worker validation or rejection result.
        """
        mutation_entrypoint = cast(SimulationMutationEntrypoint, model_entrypoint)
        if outcome.validated is not None:
            if (
                mutation_entrypoint.get_simulation(outcome.validated.simulation_id)
                is None
            ):
                logger.warning(
                    "Validated simulation location discarded because the simulation no longer exists",
                    simulation_id=outcome.validated.simulation_id,
                )
                return
            mutation_entrypoint.set_simulation_spoofed_location(
                outcome.validated.simulation_id,
                outcome.validated.lat,
                outcome.validated.lon,
                outcome.validated,
            )
            logger.info(
                "Simulation location validated",
                simulation_id=outcome.validated.simulation_id,
                position_m=outcome.validated.position_m,
                line_code=outcome.validated.line_code,
                line_troncon=outcome.validated.line_troncon,
            )
            model_entrypoint.emit_core_signal(
                CoreSignals.SIMULATION_LOCATION_VALIDATED,
                outcome.validated,
            )
            return
        if outcome.rejected is not None:
            if (
                mutation_entrypoint.get_simulation(outcome.rejected.simulation_id)
                is None
            ):
                logger.warning(
                    "Rejected simulation location discarded because the simulation no longer exists",
                    simulation_id=outcome.rejected.simulation_id,
                )
                return
            mutation_entrypoint.clear_rejected_simulation_marker(
                outcome.rejected.simulation_id,
                lat=outcome.rejected.lat,
                lon=outcome.rejected.lon,
                position_m=outcome.rejected.position_m,
                line_code=outcome.rejected.line_code,
                line_troncon=outcome.rejected.line_troncon,
            )
            logger.warning(
                "Simulation location rejected",
                simulation_id=outcome.rejected.simulation_id,
                position_m=outcome.rejected.position_m,
                line_code=outcome.rejected.line_code,
                line_troncon=outcome.rejected.line_troncon,
                reason=outcome.rejected.reason,
            )
            model_entrypoint.emit_core_signal(
                CoreSignals.SIMULATION_LOCATION_REJECTED,
                outcome.rejected,
            )

    @staticmethod
    def apply_failure_main_thread(
        model_entrypoint: CoreSignalEmitter, error: BaseException
    ) -> None:
        """Emit a generic core error for an unexpected validation failure."""
        ValidateSimulationMarkerLocationWork.emit_generic_error(
            model_entrypoint,
            source="ValidateSimulationMarkerLocationWork",
            message=str(error),
            error=error,
        )
