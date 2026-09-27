"""Mutation-result contracts for canonical phone ownership."""

import pytest

from core.adb.adb_connection import AdbConnection
from core.devices.phone import Phone
from core.devices.phone_repository import PhoneRepository


def _phone(endpoint: str, serial: str) -> Phone:
    """Build a handset with a deterministic physical identity."""
    return Phone(
        AdbConnection.observed(endpoint, state="offline"), hardware_serial=serial
    )


@pytest.mark.parametrize("collision", ["instance", "identity", "endpoint"])
def test_add_reports_rejections_without_changing_ownership(collision: str) -> None:
    """Identity and endpoint collisions leave indexes and selection intact."""
    repository = PhoneRepository()
    canonical = _phone("usb-1", "SER-1")
    candidates = {
        "instance": canonical,
        "identity": _phone("usb-2", "SER-1"),
        "endpoint": _phone("usb-1", "SER-2"),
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
    canonical = _phone("usb-1", "SER-1")
    repository.add(canonical)

    assert repository.remove(_phone("usb-2", "SER-2")) is False
    assert repository.remove(_phone("usb-1", "SER-1")) is False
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
    first = _phone("usb-1", "SER-1")
    second = _phone("usb-2", "SER-2")
    third = _phone("usb-3", "SER-3")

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
    phone = _phone("usb-1", "SER-1")
    assert repository.clear() is False
    repository.add(phone)

    assert repository.clear() is True
    assert len(repository) == 0
    assert repository.get(phone.id) is None
    assert repository.get_by_connection_id("usb-1") is None
    assert repository.working_device is None
    assert repository.clear() is False
