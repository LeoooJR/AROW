"""Shared map element base types and validated-construction markers."""

from __future__ import annotations

from abc import ABC
from typing import Self

from shapely.geometry.base import BaseGeometry


class MapElement(ABC):
    """Abstract base class for all map elements."""

    def __init__(self: Self, id: str, geometry: BaseGeometry) -> None:
        """Initialize a map element with the given id and geometry."""
        if not isinstance(geometry, BaseGeometry):
            raise TypeError("Geometry must be a BaseGeometry")
        self._id = id
        self._geometry = geometry

    @property
    def id(self: Self) -> str:
        """Return the id of the map element."""
        return self._id

    @property
    def geometry(self: Self) -> BaseGeometry:
        """Return the geometry of the map element."""
        return self._geometry

    def __eq__(self: Self, other: object) -> bool:
        """Match elements only when their reference identifier and geometry coincide."""
        if not isinstance(other, MapElement):
            return False
        return self._id == other._id and self._geometry == other._geometry

    def __hash__(self: Self) -> int:
        """Use the same identity fields for set membership as for equality."""
        return hash((self._id, self._geometry))
