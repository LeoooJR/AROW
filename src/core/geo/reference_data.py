"""Desktop access to the pinned railway reference bundle."""

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from arow_contract.domain import Milestone, MilestoneId, RailwaySectionId
from arow_contract.reference import (
    DATABASE_DATA_REVISION,
    DATABASE_SCHEMA_VERSION,
    RailwayReferenceRepository,
)
from arow_contract.snapshot import validate_reference_bundle

from application_paths import APPLICATION_PATHS, RAILWAY_BUNDLE_DIRECTORY

DATABASE_NAME = "railway_reference.sqlite"
GEOMETRY_NAME = "lignes-par-type.geojson"
BUNDLE_FILES = frozenset(
    (DATABASE_NAME, GEOMETRY_NAME, "railway_reference.import-report.json")
)


class RailwayBundleError(ValueError):
    """The packaged reference files cannot be used."""


@dataclass(frozen=True)
class SectionMetadata:
    """Display metadata for a section, including sections without geometry."""

    id: RailwaySectionId
    name: str
    gaia_id: str | None = None
    railway_type: str | None = None


@lru_cache(maxsize=4)
def _check_bundle(directory: Path) -> None:
    """Reject incomplete or mismatched railway artifacts before opening the repository."""
    try:
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        if (
            manifest["formatVersion"] != 1
            or manifest["schemaVersion"] != DATABASE_SCHEMA_VERSION
            or manifest["dataRevision"] != DATABASE_DATA_REVISION
            or set(manifest["sha256"]) != BUNDLE_FILES
        ):
            raise ValueError("manifest version or file list does not match the wheel")
        for filename, expected in manifest["sha256"].items():
            with (directory / filename).open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError(f"checksum mismatch for {filename}")
        validate_reference_bundle(directory)
    except (OSError, KeyError, TypeError, ValueError, sqlite3.Error) as error:
        raise RailwayBundleError(
            f"Railway reference bundle is missing or invalid at {directory}: {error}. "
            f"Restore the packaged {RAILWAY_BUNDLE_DIRECTORY} directory from the Desktop checkout."
        ) from error


def reference_directory() -> Path:
    """Find the reference bundle relative to the installed application."""
    return APPLICATION_PATHS.geo_datasets_dir / RAILWAY_BUNDLE_DIRECTORY


def open_reference(directory: Path | None = None) -> RailwayReferenceRepository:
    """Open only a validated reference bundle for desktop lookups."""
    root = (directory if directory is not None else reference_directory()).resolve()
    _check_bundle(root)
    return RailwayReferenceRepository(root / DATABASE_NAME)


def find_milestone(identity: MilestoneId) -> Milestone | None:
    """Look up an exact recorded position in the desktop reference."""
    with open_reference() as repository:
        return repository.find_milestone(identity)


@lru_cache(maxsize=4)
def _geometry(directory: Path) -> dict:
    """Reuse validated railway line geometry across map renders."""
    _check_bundle(directory)
    return json.loads((directory / GEOMETRY_NAME).read_text(encoding="utf-8"))


def railway_geometry() -> dict:
    """Supply the bundled line geometry to the map renderer."""
    return _geometry(reference_directory().resolve())


@lru_cache(maxsize=4)
def _section_metadata(directory: Path) -> dict[RailwaySectionId, SectionMetadata]:
    """Index searchable sections, including those with no line geometry."""
    sections: dict[RailwaySectionId, SectionMetadata] = {}
    with open_reference(directory) as repository:
        for railway in repository.load_searchable_railways():
            for section in railway.sections:
                sections[section.id] = SectionMetadata(section.id, railway.name)
    # GeoJSON also contains geometry-only sections that have no recorded PKs.
    for feature in _geometry(directory)["features"]:
        properties = feature["properties"]
        identity = RailwaySectionId(properties["code_ligne"], properties["rg_troncon"])
        sections[identity] = SectionMetadata(
            identity,
            properties["lib_ligne"],
            properties["idgaia"],
            properties["type_ligne"],
        )
    return sections


def find_section(identity: RailwaySectionId) -> SectionMetadata | None:
    """Resolve canonical section details for the desktop query and map adapters."""
    return _section_metadata(reference_directory().resolve()).get(identity)
