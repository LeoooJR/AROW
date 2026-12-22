"""Public geometry serialization helpers for geo domain persistence."""

from __future__ import annotations

import base64
from typing import cast

import shapely
from shapely.geometry.base import BaseGeometry


def serialize_geometry(
    geometry: BaseGeometry, *, json_compatible: bool = False
) -> bytes | str:
    """Serialize geometry for persistence; base64 when writing JSON metadata."""
    wkb = geometry.wkb
    if json_compatible:
        return base64.b64encode(wkb).decode("ascii")
    return wkb


def deserialize_geometry(raw: object) -> BaseGeometry:
    """Restore geometry from a payload field (raw WKB bytes or base64 text)."""
    if isinstance(raw, str):
        return shapely.from_wkb(base64.b64decode(raw))
    return shapely.from_wkb(cast(bytes, raw))
