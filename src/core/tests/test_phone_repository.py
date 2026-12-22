"""Mutation-result contracts for canonical phone ownership."""

import pytest

from core.adb.adb_connection import AdbConnection
from core.collection import Repository
from core.devices.phone import Phone
from core.devices.phone_repository import PhoneRepository


def _phone(endpoint: str, serial: str) -> Phone:
    """Build a handset with a deterministic physical identity."""
    return Phone(
        AdbConnection.observed(endpoint, state="offline"), hardware_serial=serial
    )


def test_phone_repository_supports_the_generic_repository_contract() -> None:
    """Base-typed access retains phone ownership and specialized mutations."""
    phones = PhoneRepository()
    assert isinstance(phones, Repository)
    repository: Repository[Phone] = phones
    first = _phone("usb-1", serial="SER-1")
    second = _phone("usb-2", serial="SER-2")

    assert repository.add_all([first, first, second]) is True
    assert len(repository) == 2
    assert list(repository) == [first, second]
    assert repository.get(first.id) is first
    assert phones.get(phone_id=first.id) is first
    assert first in repository
    assert _phone("usb-3", serial="SER-1") not in repository
    assert repository.add(_phone("usb-1", serial="SER-3")) is False
    assert phones.working_device is first
    assert repository.remove(first) is True
    assert phones.get_by_connection_id("usb-1") is None
    assert repository.clear() is True
    assert repository.clear() is False
    assert phones.get_by_connection_id("usb-2") is None
    assert phones.working_device is None


def test_identity_promotion_reindexes_shared_storage_and_preserves_selection() -> None:
    """Promotion retains the handset instance and both endpoint owners."""
    phones = PhoneRepository()
    repository: Repository[Phone] = phones
    phone = _phone("usb-1", serial="")
    old_identity = phone.id
    assert repository.add(phone) is True
    phone.hardware_serial = "SER-1"
    phone.add_connection(
        AdbConnection.observed("wifi-1", state="offline", connectivity_type="wifi")
    )

    phones.reindex(phone, old_identity=old_identity, old_connection_ids=("usb-1",))

    assert repository.get(old_identity) is None
    assert repository.get(phone.id) is phone
    assert list(repository) == [phone]
    assert len(repository) == 1
    assert phone in repository
    assert phones.get_by_connection_id("usb-1") is phone
    assert phones.get_by_connection_id("wifi-1") is phone
    assert phones.working_device is phone


@pytest.mark.parametrize("collision", ["instance", "identity", "endpoint"])
def test_add_reports_rejections_without_changing_ownership(collision: str) -> None:
    """Identity and endpoint collisions leave indexes and selection intact."""
    repository = PhoneRepository()
    canonical = _phone("usb-1", serial="SER-1")
    candidates = {
        "instance": canonical,
        "identity": _phone("usb-2", serial="SER-1"),
        "endpoint": _phone("usb-1", serial="SER-2"),
    }

    assert repository.add(canonical) is True
    assert repository.add(candidates[collision]) is False
    assert list(repository) == [canonical]
    assert repository.get(canonical.id) is canonical
    assert repository.get_by_connection_id("usb-1") is canonical
    assert repository.get_by_connection_id("usb-2") is None
    assert repository.working_device is canonical


def test_remove_reports_exact_instance_removal_only() -> None:
    """Missing and same-ID impostor instances cannot remove the canonical phone."""
    repository = PhoneRepository()
    canonical = _phone("usb-1", serial="SER-1")
    repository.add(canonical)

    assert repository.remove(_phone("usb-2", serial="SER-2")) is False
    assert repository.remove(_phone("usb-1", serial="SER-1")) is False
    assert repository.get_by_connection_id("usb-1") is canonical
    assert repository.working_device is canonical
    assert repository.remove(canonical) is True
    assert repository.remove(canonical) is False
    assert repository.get(canonical.id) is None
    assert repository.get_by_connection_id("usb-1") is None
    assert repository.working_device is None


def test_add_all_attempts_every_item_and_reports_any_insertion() -> None:
    """Bulk additions continue past successes and rejections without rollback."""
    repository = PhoneRepository()
    first = _phone("usb-1", serial="SER-1")
    second = _phone("usb-2", serial="SER-2")
    third = _phone("usb-3", serial="SER-3")

    assert repository.add_all([]) is False
    assert repository.add_all([first, first, second]) is True
    assert list(repository) == [first, second]
    assert repository.add_all([first, third, second]) is True
    assert list(repository) == [first, second, third]
    assert repository.add_all([first, second, third]) is False
    assert repository.working_device is first


def test_clear_reports_changes_and_clears_all_indexes() -> None:
    """Clearing an empty repository is a no-op; populated state is fully cleared."""
    repository = PhoneRepository()
    phone = _phone("usb-1", serial="SER-1")
    assert repository.clear() is False
    repository.add(phone)

    assert repository.clear() is True
    assert len(repository) == 0
    assert repository.get(phone.id) is None
    assert repository.get_by_connection_id("usb-1") is None
    assert repository.working_device is None
    assert repository.clear() is False


def test_consolidation_replaces_two_owners_without_dangling_indexes() -> None:
    """A prepared merge preserves survivor ownership and selected handset."""
    repository = PhoneRepository()
    usb = _phone("usb-1", serial="")
    wifi = _phone("wifi-1", serial="")
    assert repository.add_all([usb, wifi]) is True
    repository.working_device = wifi
    usb.add_connection(wifi.connections[0])
    usb.hardware_serial = "SER-1"

    repository.consolidate(usb, (wifi,))

    assert list(repository) == [usb]
    assert repository.get(usb.id) is usb
    assert repository.get_by_connection_id("usb-1") is usb
    assert repository.get_by_connection_id("wifi-1") is usb
    assert repository.working_device is usb


def test_consolidation_rejects_unrelated_endpoint_without_mutation() -> None:
    """Preflight may not steal an endpoint from a third canonical owner."""
    repository = PhoneRepository()
    first = _phone("usb-1", serial="")
    second = _phone("wifi-1", serial="")
    unrelated = _phone("usb-3", serial="SER-3")
    repository.add_all([first, second, unrelated])
    first.add_connection(unrelated.connections[0])

    with pytest.raises(ValueError, match="already exists"):
        repository.validate_consolidation(first, (second,), first)

    assert list(repository) == [first, second, unrelated]
    assert repository.get_by_connection_id("usb-3") is unrelated
