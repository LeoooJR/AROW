"""Station map element."""

from __future__ import annotations

from typing import Self

from shapely.geometry import Point

from core.geo.base import MapElement
from core.geo.geometry import deserialize_geometry, serialize_geometry


class Station(MapElement):
    """A station on the map."""

    def __init__(self: Self, id: str, geometry: Point) -> None:
        """Initialize a station with the given id and geometry."""
        if not isinstance(geometry, Point):
            raise TypeError("Geometry must be a Point")
        super().__init__(id, geometry=geometry)

    def serialize(self: Self, *, json_compatible: bool = False) -> dict[str, object]:
        """Serialize the station identifier and geometry.

        Args:
            json_compatible: Encode WKB as base64 text for JSON storage.

        Returns:
            Serialized station fields.
        """
        return {
            "id": self.id,
            "geometry": serialize_geometry(
                self.geometry, json_compatible=json_compatible
            ),
        }

    @classmethod
    def deserialize(cls: type[Self], payload: dict[str, object]) -> Station:
        """Deserialize a station identifier and geometry.

        Args:
            payload: Serialized station fields.

        Returns:
            Reconstructed station.

        Raises:
            KeyError: If a required field is absent.
            TypeError: If the geometry is not a point.
            ValueError: If the station identifier or geometry is invalid.
        """
        station_id = payload["id"]
        if not isinstance(station_id, str):
            raise ValueError("Station payload id must be a string")
        return cls(
            id=station_id,
            geometry=deserialize_geometry(payload["geometry"]),
        )
