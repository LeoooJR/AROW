"""Pandera schema definitions for packaged geo datasets."""

from __future__ import annotations

from typing import Self

import geopandas
import pandas as pd
import pandera.geopandas as pg
from pandera.typing import Object, Series, String
from pandera.typing.geopandas import GeoSeries


def _gares_geometry_is_point_or_empty(geom_series: geopandas.GeoSeries) -> pd.Series:
    """Stations: null geometry (missing) or a Point in WGS84 (file order: lon, lat on Point)."""
    return geom_series.isna() | (geom_series.geom_type == "Point")


class GaresDeVoyageursSchema(pg.GeoDataFrameModel):
    """Schema for the packaged passenger-station GeoJSON dataset."""

    nom: Series[String] = pg.Field(
        nullable=False, unique=True, description="The official name of the station"
    )
    libellecourt: Series[String] = pg.Field(
        nullable=False,
        unique=True,
        str_length=3,
        description="The short name of the station",
    )
    # one or more A/B/C tokens joined by semicolons (e.g. "A;B", "A:A", "A;B;A").
    segment_drg: Series[String] = pg.Field(
        nullable=False,
        str_matches=r"^(?:A|B|C)(?:;[ABC])*$",
        description="The DRG segment of the station (A/B/C tokens, semicolon-separated for composite)",
    )
    # Present in the GeoJSON; often all-null; may be filled with structured metadata in some exports.
    position_geographique: Series[Object] = pg.Field(
        nullable=True,
        description="Optional extra geographic metadata from the source (usually null).",
    )
    codeinsee: Series[String] = pg.Field(
        nullable=False,
        unique=False,
        str_matches=r"^\d{5}$",
        description="The INSEE code of the station (5 digits).",
    )
    codes_uic: Series[String] = pg.Field(
        nullable=False,
        unique=True,
        str_matches=r"^\d{8}(?:;\d{8})*$",
        description="The UIC code(s) of the station, 8 digits; multiple codes separated by ';'.",
    )
    geometry: GeoSeries = pg.Field(
        nullable=True,
        description="The geometry of the station in the WGS84 coordinate system (Point, or null).",
    )

    @pg.check("geometry", ignore_na=False)
    @classmethod
    def _check_gares_point_geometry(
        cls: type[Self], series: geopandas.GeoSeries
    ) -> bool:
        """Stations: missing geometry (NA) or Point features."""
        return bool((_gares_geometry_is_point_or_empty(series)).all())
