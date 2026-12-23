from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Final, Literal, Self

import geopandas
import pandas as pd
import pandera.geopandas as pg
import pandera.pandas as pa
from loguru import logger

from application_paths import APPLICATION_PATHS
from core.geo.dataset_schemas import GaresDeVoyageursSchema
from core.geo.exceptions import (
    DatasetCorruptionError,
    DatasetError,
    DatasetNotFoundError,
    SchemaValidationError,
)


def _preprocess_gares_de_voyageurs(
    df: geopandas.GeoDataFrame,
) -> geopandas.GeoDataFrame:
    """Preprocess the gares de voyageurs dataset."""
    without_position = df.drop(columns="position_geographique")
    typed = without_position.astype({"segment_drg": "category"})
    return typed.set_index("codes_uic", drop=False).sort_index()


@dataclass(frozen=True)
class DatasetDefinition:
    """Immutable metadata and validation rules for one packaged dataset."""

    id: str
    name: str
    lg: str
    format: Literal["csv", "json", "geojson", "shapefile", "parquet", "sqlite"]
    # Text encoding for the file (GeoJSON, CSV, etc.);
    encoding: str | None
    last_update: str | None
    hash: str  # sha256sum
    schema: pa.DataFrameSchema | pg.GeoDataFrameSchema
    preprocessing: (
        Callable[
            [geopandas.GeoDataFrame | pd.DataFrame],
            geopandas.GeoDataFrame | pd.DataFrame,
        ]
        | None
    ) = None

    @property
    def full_path(self: Self) -> Path:
        """Return the resolved path of the packaged dataset asset."""
        return APPLICATION_PATHS.geo_dataset_file(".".join([self.name, self.format]))


class DatasetRepository:
    """Static catalogue of packaged geospatial dataset definitions."""

    BASE_URL = APPLICATION_PATHS.geo_datasets_dir

    DATASET_DEFINITIONS: Final[Dict[str, DatasetDefinition]] = {
        "gares-de-voyageurs": DatasetDefinition(
            id="gares-de-voyageurs",
            name="gares-de-voyageurs",
            lg="fr",
            format="geojson",
            encoding="utf-8",
            last_update=None,
            hash="65cea4575dda5b43f42626d1377f6e340fe173f3d7db3cafd879099686b12588",
            schema=GaresDeVoyageursSchema,
            preprocessing=_preprocess_gares_de_voyageurs,
        ),
    }

    @classmethod
    def get_all_dataset_definitions(cls: type[Self]) -> list[DatasetDefinition]:
        """Return every registered dataset definition."""
        return list(cls.DATASET_DEFINITIONS.values())

    @classmethod
    def get_dataset_definition(cls: type[Self], id: str) -> DatasetDefinition | None:
        """Return a registered dataset definition by identifier."""
        return cls.DATASET_DEFINITIONS.get(id, None)


class DatasetManager:
    """Manager for datasets."""

    REPOSITORY: Final[DatasetRepository] = DatasetRepository()

    @classmethod
    def _get_required_definition(cls: type[Self], dataset_id: str) -> DatasetDefinition:
        """Return a dataset definition or raise when the id is unknown."""
        definition = cls.REPOSITORY.get_dataset_definition(dataset_id)
        if definition is None:
            raise DatasetNotFoundError(
                dataset_id,
                f"Dataset {dataset_id!r} not found",
            )
        return definition

    @classmethod
    def _ensure_dataset_file(cls: type[Self], definition: DatasetDefinition) -> Path:
        """Verify the packaged asset path exists and is a regular file."""
        path = definition.full_path
        if not path.exists():
            logger.error(
                "Dataset asset missing",
                dataset_id=definition.id,
                path=str(path),
                format=definition.format,
            )
            raise DatasetNotFoundError(
                definition.id,
                f"Dataset asset not found: {path}",
                path=path,
            )
        if not path.is_file():
            logger.error(
                "Dataset asset is not a file",
                dataset_id=definition.id,
                path=str(path),
                format=definition.format,
            )
            raise DatasetNotFoundError(
                definition.id,
                f"Dataset asset is not a file: {path}",
                path=path,
            )
        return path

    @classmethod
    def _verify_dataset_hash(cls: type[Self], definition: DatasetDefinition) -> None:
        """Verify the on-disk asset matches the catalog SHA-256 hash."""
        path = cls._ensure_dataset_file(definition)
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        actual_hash = digest.hexdigest()
        if actual_hash != definition.hash:
            logger.error(
                "Dataset asset hash mismatch",
                dataset_id=definition.id,
                path=str(path),
                format=definition.format,
                expected_hash=definition.hash,
                actual_hash=actual_hash,
            )
            raise DatasetCorruptionError(
                definition.id,
                f"Dataset asset hash mismatch for {definition.id!r}: {path}",
                path=path,
                expected_hash=definition.hash,
                actual_hash=actual_hash,
            )

    @classmethod
    def _preflight_dataset_asset(
        cls: type[Self], definition: DatasetDefinition
    ) -> None:
        """Ensure the dataset asset exists and matches its catalog hash."""
        cls._verify_dataset_hash(definition)

    @classmethod
    def _wrap_dataset_read_error(
        cls: type[Self],
        definition: DatasetDefinition,
        error: Exception,
        *,
        operation: str,
    ) -> None:
        """Re-raise dataset-layer errors and wrap unexpected read failures."""
        if isinstance(error, DatasetError):
            raise error
        path = definition.full_path
        logger.error(
            "Dataset asset read failed",
            dataset_id=definition.id,
            path=str(path),
            format=definition.format,
            operation=operation,
            error=str(error),
            exc_info=True,
        )
        raise DatasetCorruptionError(
            definition.id,
            f"Failed to read dataset {definition.id!r} ({operation}): {path}",
            path=path,
        ) from error

    @classmethod
    def read(
        cls: type[Self], id: str, encoding: str | None = None
    ) -> geopandas.GeoDataFrame | pd.DataFrame:
        """Read a dataset from the repository.

        Args:
            id: The dataset id.
            encoding: Text encoding; defaults to :attr:`DatasetDefinition.encoding` for the id
                (``utf-8`` for shipped GeoJSON, ``latin-1`` for the referentiel PK CSV). Pass
                a value to override the definition.

        Returns:
            The dataset as a geopandas.GeoDataFrame or pd.DataFrame.

        Raises:
            DatasetNotFoundError: Unknown dataset id or missing asset file.
            DatasetCorruptionError: Hash mismatch or unreadable/corrupted asset.
            SchemaValidationError: Schema validation failed after a successful read.
        """
        definition = cls._get_required_definition(id)
        cls._preflight_dataset_asset(definition)

        effective_encoding = encoding if encoding is not None else definition.encoding
        if effective_encoding is None:
            effective_encoding = "utf-8"

        try:
            if definition.format in ["geojson", "shapefile"]:
                gdf: geopandas.GeoDataFrame = geopandas.read_file(
                    definition.full_path, encoding=effective_encoding
                )
                validated_gdf = cls._validate(definition, gdf)
                return cls._preprocess(definition, validated_gdf)

            if definition.format == "csv":
                df: pd.DataFrame = pd.read_csv(
                    definition.full_path,
                    sep=";",
                    header=0,
                    encoding=effective_encoding,
                )
                validated_df = cls._validate(definition, df)
                return cls._preprocess(definition, validated_df)

            if definition.format == "json":
                raise NotImplementedError

            if definition.format == "parquet":
                raise NotImplementedError

            raise DatasetCorruptionError(
                definition.id,
                f"Unsupported dataset format {definition.format!r} for {definition.id!r}",
                path=definition.full_path,
            )
        except NotImplementedError:
            raise
        except Exception as error:
            cls._wrap_dataset_read_error(
                definition,
                error,
                operation=f"read:{definition.format}",
            )
            raise AssertionError("unreachable")

    @classmethod
    def _validate(
        cls: type[Self],
        definition: DatasetDefinition,
        data: geopandas.GeoDataFrame | pd.DataFrame,
    ) -> geopandas.GeoDataFrame | pd.DataFrame:
        """Validate the data against the schema.

        Args:
            definition: The dataset definition.
            data: The data to validate.

        Returns:
            The validated data.
        """

        try:
            validated_data: geopandas.GeoDataFrame | pd.DataFrame = (
                definition.schema.validate(check_obj=data, lazy=True)
            )
            return validated_data
        except pa.errors.SchemaErrors as e:
            logger.error(
                "Dataset validation failed",
                definition=definition,
                errors=e,
            )
            raise SchemaValidationError from e

    @classmethod
    def _preprocess(
        cls: type[Self],
        definition: DatasetDefinition,
        data: geopandas.GeoDataFrame | pd.DataFrame,
    ) -> geopandas.GeoDataFrame | pd.DataFrame:
        """Preprocess the data."""
        if definition.preprocessing:
            return definition.preprocessing(data)
        return data
