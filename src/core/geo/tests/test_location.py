"""Round trips for stored locations and their exact PK identities."""

from arow_contract.domain import MilestoneId, RailwaySectionId

from core.geo.location import Location
from core.geo.reference_data import find_milestone


def test_location_payload_round_trip_without_poi() -> None:
    location = Location(lat=48.885333, lon=2.363530)
    assert Location.deserialize(location.serialize()) == location


def test_saved_target_reopens_using_its_exact_identity_and_canonical_coordinates() -> (
    None
):
    identity = MilestoneId(RailwaySectionId("893000", 1), 499752)
    point = find_milestone(identity)
    assert point is not None
    location = Location(
        lat=point.coordinates.latitude, lon=point.coordinates.longitude, poi=point
    )
    serialized = location.serialize()
    assert serialized["poi"] == {
        "line_code": "893000",
        "section_rank": 1,
        "position_m": 499752,
    }
    # Coordinates are resolved again from the pinned contract during restore.
    assert Location.deserialize({**serialized, "lat": 0.0, "lon": 0.0}) == location


def test_legacy_kilometre_target_loads_as_unset() -> None:
    assert Location.deserialize(
        {"lat": 45, "lon": 4, "poi": {"km": 509, "line": {}}}
    ).is_default()
