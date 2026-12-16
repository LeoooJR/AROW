"""Location payloads with canonical railway identities."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import cast

from arow_contract.domain import Milestone, MilestoneId, RailwaySectionId

from core.geo.reference_data import find_milestone
from core.payload import Payload


@dataclass(frozen=True, unsafe_hash=True)
class Location(Payload):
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

    def is_default(self) -> bool:
        return self.lat == 0.0 and self.lon == 0.0 and self.poi is None

    def serialize(self, **kwargs) -> dict[str, object]:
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
    def deserialize(cls, payload: dict[str, object], **kwargs) -> Location:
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
