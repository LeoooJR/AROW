"""Location payloads with canonical railway identities."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Self, cast

from arow_contract.domain import Milestone, MilestoneId, RailwaySectionId

from core.geo.reference_data import find_milestone


@dataclass(frozen=True, unsafe_hash=True)
class Location:
    """Location with an optional recorded milestone."""

    lat: float = field(
        metadata={"description": "The latitude of the location"}, default=0.0
    )
    lon: float = field(
        metadata={"description": "The longitude of the location"}, default=0.0
    )
    poi: Milestone | None = field(
        metadata={"description": "The point of interest at the given location"},
        default=None,
    )

    def is_default(self: Self) -> bool:
        """Identify the empty value used when a simulation has no location."""
        return self.lat == 0.0 and self.lon == 0.0 and self.poi is None

    def serialize(self: Self) -> dict[str, object]:
        """Keep stable milestone IDs in saves while allowing coordinate-only locations."""
        poi = self.poi
        return {
            "lat": self.lat,
            "lon": self.lon,
            "poi": (
                None
                if poi is None
                else {
                    "line_code": poi.line_code,
                    "section_rank": poi.section_rank,
                    "position_m": poi.position_meters,
                }
            ),
        }

    @classmethod
    def deserialize(cls: type[Self], payload: dict[str, object]) -> Location:
        """Resolve saved milestones against current reference data before reuse."""
        poi_payload = payload.get("poi")
        if isinstance(poi_payload, dict):
            if "km" in poi_payload and "position_m" not in poi_payload:
                return cls()
            try:
                identity = MilestoneId(
                    RailwaySectionId(
                        poi_payload["line_code"], poi_payload["section_rank"]
                    ),
                    poi_payload["position_m"],
                )
            except (KeyError, TypeError, ValueError):
                return cls()
            poi = find_milestone(identity)
            if poi is None:
                return cls()
            return cls(
                lat=poi.coordinates.latitude, lon=poi.coordinates.longitude, poi=poi
            )
        return cls(
            lat=float(cast(float | int | str, payload.get("lat", 0.0))),
            lon=float(cast(float | int | str, payload.get("lon", 0.0))),
        )
