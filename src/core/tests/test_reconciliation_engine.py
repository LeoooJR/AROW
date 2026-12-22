"""Tests for physical-phone/ADB-connection reconciliation."""

from __future__ import annotations

import datetime

import pytest

from core.adb.adb_connection import AdbConnection
from core.devices.phone import Phone
from core.devices.phone_repository import PhoneRepository
from core.devices.reconciliation import (
    PhoneAdded,
    PhoneIdentityChanged,
    PhoneMerged,
    PhoneRemoved,
    PhoneUpdated,
    ReconciliationEngine,
)


def _phone(
    connection_id: str,
    *,
    serial: str = "",
    state: str = "device",
    kind: str = "usb",
    at: datetime.datetime | None = None,
) -> Phone:
    return Phone(
        AdbConnection.observed(
            connection_id,
            state=state,
            connectivity_type=kind,  # type: ignore[arg-type]
            observed_at=at,
        ),
        hardware_serial=serial,
        model="Pixel",
    )


def _repository(phones: tuple[Phone, ...] = ()) -> PhoneRepository:
    """Start reconciliation with known owners already registered."""
    repository = PhoneRepository()
    repository.add_all(list(phones))
    return repository


def test_simultaneous_usb_and_wifi_group_into_one_physical_phone() -> None:
    usb = _phone("usb-1", serial="SERIAL-1")
    wifi = _phone("192.168.1.2:5555", serial="SERIAL-1", kind="wifi")
    repository = _repository()

    result = ReconciliationEngine().reconcile(repository, [wifi, usb])

    phone = repository.get("hw:v1:SERIAL-1")
    assert result.has_changes is True
    assert result.changes == (PhoneAdded("hw:v1:SERIAL-1"),)
    assert phone is usb
    assert [connection.id for connection in phone.connections] == [
        "192.168.1.2:5555",
        "usb-1",
    ]
    assert phone.target_connection is not None
    assert phone.target_connection.id == "usb-1"


def test_same_snapshot_is_independent_of_repository_history() -> None:
    paired = _phone("usb-1", serial="SERIAL-1")
    repository = _repository((paired,))
    usb = _phone("usb-1", serial="SERIAL-1")
    wifi = _phone("wifi-1", serial="SERIAL-1", kind="wifi")

    ReconciliationEngine().reconcile(repository, [usb, wifi])

    assert len(repository) == 1
    assert repository.get("hw:v1:SERIAL-1") is paired
    assert {item.id for item in paired.connections} == {"usb-1", "wifi-1"}


def test_missing_connection_is_pruned_but_phone_instance_survives() -> None:
    paired = _phone("usb-1", serial="SERIAL-1")
    paired.add_connection(
        AdbConnection.observed("wifi-1", state="device", connectivity_type="wifi")
    )
    repository = _repository((paired,))

    result = ReconciliationEngine().reconcile(
        repository, [_phone("usb-1", serial="SERIAL-1")]
    )

    assert result.changes == (PhoneUpdated(paired.id),)
    assert repository.get("hw:v1:SERIAL-1") is paired
    assert [connection.id for connection in paired.connections] == ["usb-1"]


def test_absent_phone_is_removed_by_physical_identity() -> None:
    paired = _phone("usb-1", serial="SERIAL-1")
    repository = _repository((paired,))

    result = ReconciliationEngine().reconcile(repository, [])

    assert result.changes == (PhoneRemoved("hw:v1:SERIAL-1"),)
    assert result.removals == (PhoneRemoved("hw:v1:SERIAL-1"),)
    assert len(repository) == 0


def test_active_timestamp_advances_and_inactive_preserves() -> None:
    earlier = datetime.datetime(2025, 6, 15, 10, 30)
    later = datetime.datetime(2025, 6, 15, 10, 31)
    paired = _phone("usb-1", serial="SERIAL-1", at=earlier)
    repository = _repository((paired,))

    active_result = ReconciliationEngine().reconcile(
        repository, [_phone("usb-1", serial="SERIAL-1", at=later)]
    )
    inactive_result = ReconciliationEngine().reconcile(
        repository,
        [_phone("usb-1", serial="SERIAL-1", state="offline")],
    )

    assert active_result.changes == (PhoneUpdated(paired.id),)
    assert inactive_result.changes == (PhoneUpdated(paired.id),)
    assert paired.connections[0].last_connection == later


def test_provisional_identity_promotes_and_reports_rebinding() -> None:
    paired = _phone("usb-1")
    old_identity = paired.identity.value
    repository = _repository((paired,))

    result = ReconciliationEngine().reconcile(
        repository, [_phone("usb-1", serial="SERIAL-1")]
    )

    assert result.identity_changes == (
        PhoneIdentityChanged(old_identity, "hw:v1:SERIAL-1"),
    )
    assert repository.get("hw:v1:SERIAL-1") is paired


def test_identity_promotion_merges_usb_and_wifi_into_canonical_phone() -> None:
    paired = _phone("usb-1")
    old_identity = paired.identity.value
    repository = _repository((paired,))
    usb = _phone("usb-1", serial="SERIAL-1")
    wifi = _phone("wifi-1", serial="SERIAL-1", kind="wifi")

    result = ReconciliationEngine().reconcile(repository, [wifi, usb])

    assert result.changes == (PhoneIdentityChanged(old_identity, "hw:v1:SERIAL-1"),)
    assert repository.get("hw:v1:SERIAL-1") is paired
    assert [connection.id for connection in paired.connections] == [
        "usb-1",
        "wifi-1",
    ]
    assert paired.target_connection is not None
    assert paired.target_connection.id == "usb-1"


@pytest.mark.parametrize("reverse", [False, True])
def test_mixed_tier_one_and_owned_endpoint_form_one_snapshot(*, reverse: bool) -> None:
    """Missing serial on an owned endpoint cannot split its known handset."""
    paired = _phone("usb-1", serial="SERIAL-1")
    paired.add_connection(
        AdbConnection.observed("wifi-1", state="device", connectivity_type="wifi")
    )
    repository = _repository((paired,))
    usb = _phone("usb-1", serial="SERIAL-1")
    wifi = _phone("wifi-1", kind="wifi")
    observations = [wifi, usb] if reverse else [usb, wifi]
    originals = [phone.serialize() for phone in observations]

    ReconciliationEngine().reconcile(repository, observations)

    assert len(repository) == 1
    assert repository.get(paired.id) is paired
    assert {connection.id for connection in paired.connections} == {"usb-1", "wifi-1"}
    assert repository.get_by_connection_id("usb-1") is paired
    assert repository.get_by_connection_id("wifi-1") is paired
    assert [phone.serialize() for phone in observations] == originals


def test_provisional_owner_bridges_tier_one_and_unknown_endpoints() -> None:
    """One owned Tier-1 observation identifies its owner's other endpoints."""
    paired = _phone("usb-1")
    paired.add_connection(
        AdbConnection.observed("wifi-1", state="device", connectivity_type="wifi")
    )
    old_id = paired.id
    repository = _repository((paired,))

    report = ReconciliationEngine().reconcile(
        repository,
        [
            _phone("wifi-1", kind="wifi"),
            _phone("usb-1", serial="SERIAL-1"),
            _phone("wifi-2", serial="SERIAL-1", kind="wifi"),
        ],
    )

    assert report.changes == (PhoneIdentityChanged(old_id, "hw:v1:SERIAL-1"),)
    assert len(repository) == 1
    assert {connection.id for connection in paired.connections} == {
        "usb-1",
        "wifi-1",
        "wifi-2",
    }


@pytest.mark.parametrize("reverse", [False, True])
def test_shared_serial_consolidates_two_provisional_owners(*, reverse: bool) -> None:
    """All endpoint owners join one validated Tier-1 physical-phone group."""
    usb = _phone("usb-1")
    wifi = _phone("wifi-1", kind="wifi")
    repository = _repository((usb, wifi))
    usb_id, wifi_id = usb.id, wifi.id
    observations = [
        _phone("usb-1", serial="SERIAL-1"),
        _phone("wifi-1", serial="SERIAL-1", kind="wifi"),
    ]
    if reverse:
        observations.reverse()
    originals = [phone.serialize() for phone in observations]

    report = ReconciliationEngine().reconcile(repository, observations)

    assert list(repository) == [usb]
    assert usb.id == "hw:v1:SERIAL-1"
    assert report.changes == (
        PhoneIdentityChanged(usb_id, usb.id),
        PhoneMerged(wifi_id, usb.id),
    )
    assert repository.working_device is usb
    assert repository.get_by_connection_id("usb-1") is usb
    assert repository.get_by_connection_id("wifi-1") is usb
    assert {connection.id for connection in usb.connections} == {"usb-1", "wifi-1"}
    assert [phone.serialize() for phone in observations] == originals


def test_keyless_owned_endpoint_joins_multi_owner_tier_one_group() -> None:
    """An owner's unknown endpoint remains linked to the agreed physical phone."""
    first = _phone("usb-1")
    first.add_connection(AdbConnection.observed("wifi-1", state="device"))
    second = _phone("wifi-2", kind="wifi")
    repository = _repository((first, second))
    previous_id = first.id
    second_id = second.id

    report = ReconciliationEngine().reconcile(
        repository,
        [
            _phone("wifi-1", kind="wifi"),
            _phone("wifi-2", serial="SERIAL-1", kind="wifi"),
            _phone("usb-1", serial="SERIAL-1"),
        ],
    )

    assert report.changes == (
        PhoneIdentityChanged(previous_id, first.id),
        PhoneMerged(second_id, first.id),
    )
    assert {connection.id for connection in first.connections} == {
        "usb-1",
        "wifi-1",
        "wifi-2",
    }


def test_consolidation_preserves_absorbed_inactive_timestamp() -> None:
    """A previously active endpoint keeps its time after inactive observation."""
    earlier = datetime.datetime(2025, 6, 15, 10, 30)
    first = _phone("usb-1", at=earlier)
    second = _phone("wifi-1", kind="wifi", at=earlier)
    repository = _repository((first, second))

    ReconciliationEngine().reconcile(
        repository,
        [
            _phone("usb-1", serial="SERIAL-1"),
            _phone("wifi-1", serial="SERIAL-1", state="offline", kind="wifi"),
        ],
    )

    wifi = first.connection_by_id("wifi-1")
    assert wifi is not None
    assert wifi.state == "offline"
    assert wifi.last_connection == earlier


def test_established_tier_one_owner_survives_provisional_absorption() -> None:
    """An established identity outranks selected provisional ownership."""
    provisional = _phone("usb-1")
    established = _phone("wifi-1", serial="SERIAL-1", kind="wifi")
    repository = _repository((provisional, established))
    provisional_id = provisional.id

    report = ReconciliationEngine().reconcile(
        repository,
        [
            _phone("usb-1", serial="SERIAL-1"),
            _phone("wifi-1", serial="SERIAL-1", kind="wifi"),
        ],
    )

    assert list(repository) == [established]
    assert report.merges == (PhoneMerged(provisional_id, established.id),)
    assert repository.working_device is established
    assert repository.get_by_connection_id("usb-1") is established


def test_selected_provisional_owner_survives_over_usb_owner() -> None:
    """Selection precedes transport preference among provisional owners."""
    usb = _phone("usb-1")
    wifi = _phone("wifi-1", kind="wifi")
    repository = _repository((usb, wifi))
    repository.working_device = wifi
    usb_id = usb.id

    report = ReconciliationEngine().reconcile(
        repository,
        [
            _phone("usb-1", serial="SERIAL-1"),
            _phone("wifi-1", serial="SERIAL-1", kind="wifi"),
        ],
    )

    assert list(repository) == [wifi]
    assert repository.working_device is wifi
    assert report.merges == (PhoneMerged(usb_id, wifi.id),)


def test_multiple_provisional_owners_without_tier_one_cannot_merge() -> None:
    """A raw observation spanning owners needs physical evidence to merge."""
    first = _phone("usb-1")
    second = _phone("wifi-1", kind="wifi")
    repository = _repository((first, second))
    observation = _phone("usb-1")
    observation.add_connection(
        AdbConnection.observed("wifi-1", state="device", connectivity_type="wifi")
    )

    with pytest.raises(ValueError, match="ownership conflict"):
        ReconciliationEngine().reconcile(repository, [observation])

    assert list(repository) == [first, second]


def test_conflicting_serial_after_valid_row_aborts_two_owner_merge() -> None:
    """Every component is validated before even an unrelated addition."""
    first = _phone("usb-1")
    first.add_connection(AdbConnection.observed("wifi-2", state="device"))
    second = _phone("wifi-1", kind="wifi")
    repository = _repository((first, second))
    originals = [(phone, phone.serialize()) for phone in repository]
    valid = _phone("new-1", serial="NEW-1")

    with pytest.raises(ValueError, match="conflict"):
        ReconciliationEngine().reconcile(
            repository,
            [
                valid,
                _phone("usb-1", serial="SERIAL-1"),
                _phone("wifi-1", serial="SERIAL-1", kind="wifi"),
                _phone("wifi-2", serial="SERIAL-2", kind="wifi"),
            ],
        )

    assert [(phone, phone.serialize()) for phone in repository] == originals
    assert repository.get(valid.id) is None
    assert repository.working_device is first


def test_one_multi_endpoint_observation_keeps_its_owned_connection() -> None:
    """A grouped observation cannot claim its canonical phone twice."""
    paired = _phone("usb-1", serial="SERIAL-1")
    repository = _repository((paired,))
    observed = _phone("usb-1", serial="SERIAL-1")
    observed.add_connection(
        AdbConnection.observed("wifi-1", state="device", connectivity_type="wifi")
    )

    report = ReconciliationEngine().reconcile(repository, [observed])

    assert report.has_changes is True
    assert len(repository) == 1
    assert repository.get(paired.id) is paired
    assert {connection.id for connection in paired.connections} == {"usb-1", "wifi-1"}


def test_multi_endpoint_observation_cannot_join_two_owners() -> None:
    """A single raw aggregate with endpoints owned by two phones is invalid."""
    first = _phone("usb-1", serial="SERIAL-1")
    second = _phone("usb-2", serial="SERIAL-2")
    repository = _repository((first, second))
    observed = _phone("usb-1")
    observed.add_connection(AdbConnection.observed("usb-2", state="device"))
    valid = _phone("new-1", serial="NEW-1")

    with pytest.raises(ValueError, match="ownership conflict"):
        ReconciliationEngine().reconcile(repository, [valid, observed])

    assert list(repository) == [first, second]
    assert repository.get(valid.id) is None


@pytest.mark.parametrize("conflict", ["owner_key", "two_owners", "two_keys"])
def test_conflicting_evidence_aborts_before_any_mutation(conflict: str) -> None:
    """A later conflict cannot partially apply an earlier valid observation."""
    paired = _phone("usb-1", serial="SERIAL-1" if conflict != "two_keys" else "")
    repository = _repository((paired,))
    conflicting = _phone("usb-1", serial="SERIAL-2")
    if conflict == "two_owners":
        other = _phone("usb-2", serial="SERIAL-2")
        repository.add(other)
        conflicting = _phone("usb-2", serial="SERIAL-1")
    elif conflict == "two_keys":
        paired.add_connection(AdbConnection.observed("wifi-1", state="device"))
        repository.reindex(
            paired, old_identity=paired.id, old_connection_ids=("usb-1",)
        )
    before = [(phone, phone.serialize()) for phone in repository]
    valid = _phone("new-1", serial="NEW-1")
    observations = [valid, conflicting]
    if conflict == "two_keys":
        observations.append(_phone("wifi-1", serial="SERIAL-1"))
    observed_before = [phone.serialize() for phone in observations]

    with pytest.raises(ValueError, match="conflict"):
        ReconciliationEngine().reconcile(repository, observations)

    assert [(phone, phone.serialize()) for phone in repository] == before
    assert repository.working_device is paired
    assert repository.get_by_connection_id("usb-1") is paired
    assert repository.get(valid.id) is None
    assert [phone.serialize() for phone in observations] == observed_before


def test_tier_two_lookalikes_remain_separate() -> None:
    first = _phone("usb-1")
    second = _phone("wifi-1", kind="wifi")
    for phone in (first, second):
        phone.manufacturer = "Google"
        assert phone.stable_key.startswith("fp:v1:")
    repository = _repository()

    ReconciliationEngine().reconcile(repository, [first, second])

    assert len(repository) == 2


def test_empty_reconciliation_returns_an_empty_report() -> None:
    result = ReconciliationEngine().reconcile(_repository(), [])

    assert result.has_changes is False
    assert result.changes == ()
    assert result.identity_changes == ()
    assert result.removals == ()


def test_duplicate_connection_keeps_the_last_observation() -> None:
    repository = _repository()
    active = _phone("usb-1", state="device")
    offline = _phone("usb-1", state="offline")

    result = ReconciliationEngine().reconcile(repository, [active, offline])

    stored = repository.get(offline.id)
    assert result.changes == (PhoneAdded(offline.id),)
    assert stored is offline
    assert stored.connections[0].state == "offline"


def test_events_follow_discovery_then_repository_removal_order() -> None:
    first_stale = _phone("stale-1", serial="STALE-1")
    second_stale = _phone("stale-2", serial="STALE-2")
    first_new = _phone("new-1", serial="NEW-1")
    second_new = _phone("new-2", serial="NEW-2")
    repository = _repository((first_stale, second_stale))

    result = ReconciliationEngine().reconcile(repository, [first_new, second_new])

    assert result.changes == (
        PhoneAdded(first_new.id),
        PhoneAdded(second_new.id),
        PhoneRemoved(first_stale.id),
        PhoneRemoved(second_stale.id),
    )


def test_register_pairing_adds_phone_without_removing_unrelated_phone() -> None:
    existing = _phone("usb-1", serial="SERIAL-1")
    paired = _phone("wifi-2", serial="SERIAL-2", kind="wifi")
    repository = _repository((existing,))

    registration = ReconciliationEngine().register_pairing(repository, paired)

    assert registration.phone is paired
    assert registration.identity_change is None
    assert repository.get(existing.id) is existing
    assert repository.get(paired.id) is paired


def test_register_pairing_uses_tier_one_match_and_keeps_old_endpoint() -> None:
    existing = _phone("usb-1", serial="SERIAL-1")
    repository = _repository((existing,))
    paired = _phone("wifi-1", serial="SERIAL-1", kind="wifi")

    registration = ReconciliationEngine().register_pairing(repository, paired)

    assert registration.phone is existing
    assert registration.identity_change is None
    assert repository.get_by_connection_id("usb-1") is existing
    assert repository.get_by_connection_id("wifi-1") is existing


def test_register_pairing_promotes_owned_provisional_phone() -> None:
    existing = _phone("usb-1")
    previous_id = existing.id
    repository = _repository((existing,))

    registration = ReconciliationEngine().register_pairing(
        repository, _phone("usb-1", serial="SERIAL-1")
    )

    assert registration.phone is existing
    assert registration.identity_change == PhoneIdentityChanged(
        previous_id, "hw:v1:SERIAL-1"
    )
    assert repository.get(previous_id) is None
    assert repository.get(existing.id) is existing


def test_register_pairing_rejects_conflicting_evidence_before_mutation() -> None:
    first = _phone("usb-1", serial="SERIAL-1")
    second = _phone("usb-2", serial="SERIAL-2")
    repository = _repository((first, second))

    with pytest.raises(ValueError, match="different phones"):
        ReconciliationEngine().register_pairing(
            repository, _phone("usb-2", serial="SERIAL-1")
        )

    assert repository.get_by_connection_id("usb-2") is second
    assert first.connection_by_id("usb-2") is None


def test_register_pairing_rejects_silent_repository_add_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = _repository()
    paired = _phone("usb-1", serial="SERIAL-1")
    monkeypatch.setattr(repository, "add", lambda phone: False)

    with pytest.raises(ValueError, match="not added"):
        ReconciliationEngine().register_pairing(repository, paired)

    assert len(repository) == 0


def test_rejected_discovery_addition_does_not_record_event(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rejected insertions must not advertise repository-visible changes."""
    repository = _repository()
    monkeypatch.setattr(repository, "add", lambda phone: False)

    report = ReconciliationEngine().reconcile(repository, [_phone("usb-1")])

    assert report.changes == ()
    assert report.has_changes is False
    assert len(repository) == 0


def test_rejected_discovery_removal_does_not_record_event(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rejected removals retain canonical ownership without a removal event."""
    phone = _phone("usb-1")
    repository = _repository((phone,))
    monkeypatch.setattr(repository, "remove", lambda phone: False)

    report = ReconciliationEngine().reconcile(repository, [])

    assert report.changes == ()
    assert report.has_changes is False
    assert phone in repository


def test_register_pairing_verifies_ownership_after_reported_addition(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A claimed success without canonical ownership is still rejected."""
    repository = _repository()
    monkeypatch.setattr(repository, "add", lambda phone: True)

    with pytest.raises(ValueError, match="not added"):
        ReconciliationEngine().register_pairing(repository, _phone("usb-1"))
