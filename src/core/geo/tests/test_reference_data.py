"""Integration with the packaged Python railway contract."""

import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

import pytest
from arow_contract.domain import MilestoneId, RailwaySectionId

from core.geo.reference_data import (
    BUNDLE_FILES,
    RailwayBundleError,
    find_milestone,
    find_section,
    open_reference,
    reference_directory,
)


@pytest.mark.parametrize(
    ("code", "rank", "position_m", "label"),
    [
        ("893000", 1, 499752, "499+752"),
        ("893000", 1, 509000, "509+000"),
        ("008000", 1, 0, "000+000"),
    ],
)
def test_exact_lookup_preserves_full_identity(
    code: str, *, rank: int, position_m: int, label: str
) -> None:
    """Verify the packaged bundle retains exact metre positions, including zero."""
    identity = MilestoneId(RailwaySectionId(code, rank), position_m)
    point = find_milestone(identity)
    assert point is not None
    assert point.id == identity
    assert point.label == label


def test_exact_lookup_has_no_nearest_or_other_section_fallback() -> None:
    """Guard against resolving the requested PK to a different physical location."""
    assert find_milestone(MilestoneId(RailwaySectionId("893000", 1), 500752)) is None
    assert find_milestone(MilestoneId(RailwaySectionId("893000", 2), 509000)) is None


def test_section_without_geometry_has_metadata() -> None:
    """Keep sections discoverable before their geometry is available."""
    section = find_section(RailwaySectionId("008000", 1))
    assert section is not None
    assert section.name
    assert section.gaia_id is None
    assert section.railway_type is None


def _copy_bundle(tmp_path: Path) -> None:
    """Isolate destructive bundle-validation fixtures from the installed reference data."""
    source = reference_directory()
    for name in BUNDLE_FILES | {"manifest.json"}:
        shutil.copyfile(source / name, tmp_path / name)


def test_changed_geojson_fails_before_the_repository_opens(tmp_path: Path) -> None:
    """Enforce the bundle integrity check even when a file remains valid JSON."""
    _copy_bundle(tmp_path)
    geometry = tmp_path / "lignes-par-type.geojson"
    with geometry.open("ab") as stream:
        stream.write(b" ")
    with pytest.raises(
        RailwayBundleError, match="checksum mismatch for lignes-par-type.geojson"
    ):
        open_reference(tmp_path)


def test_mismatched_sqlite_and_geojson_fail_even_with_valid_checksums(
    tmp_path: Path,
) -> None:
    """Reject a mixed-revision bundle whose individual artifacts are intact."""
    _copy_bundle(tmp_path)
    geometry = tmp_path / "lignes-par-type.geojson"
    document = json.loads(geometry.read_text(encoding="utf-8"))
    document["features"][0]["properties"]["lib_ligne"] += " (different snapshot)"
    geometry.write_text(json.dumps(document), encoding="utf-8")

    manifest_path = tmp_path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["sha256"][geometry.name] = hashlib.sha256(
        geometry.read_bytes()
    ).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(RailwayBundleError, match="GeoJSON and SQLite disagree"):
        open_reference(tmp_path)


def test_opened_reference_is_read_only(tmp_path: Path) -> None:
    """Protect bundled reference data from accidental writes through a live connection."""
    _copy_bundle(tmp_path)
    with open_reference(tmp_path) as repository:
        connection = repository._connection
        assert connection is not None
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            connection.execute("CREATE TABLE write_test (id INTEGER)")
