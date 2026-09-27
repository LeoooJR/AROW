"""Tests for identity ownership in the generic repository."""

from dataclasses import dataclass

import pytest

from core.collection import Repository


@dataclass
class _Item:
    id: str


def test_repository_membership_requires_the_stored_instance() -> None:
    repository = Repository[_Item]()
    stored = _Item(id="item-1")
    same_id_clone = _Item(id="item-1")
    assert repository.add(stored) is True

    assert stored in repository
    assert same_id_clone not in repository
    assert repository.get("item-1") is stored


def test_repository_rejects_removing_a_same_id_clone() -> None:
    repository = Repository[_Item]()
    stored = _Item(id="item-1")
    repository.add(stored)

    with pytest.raises(ValueError, match="not the stored repository instance"):
        repository.remove(_Item(id="item-1"))

    assert repository.get("item-1") is stored


def test_repository_distinguishes_missing_items_and_removes_the_stored_instance() -> (
    None
):
    repository = Repository[_Item]()
    stored = _Item(id="item-1")
    repository.add(stored)

    with pytest.raises(ValueError, match="does not exist"):
        repository.remove(_Item(id="missing"))

    assert repository.remove(stored) is True

    assert repository.get("item-1") is None
    assert len(repository) == 0


def test_repository_bulk_addition_and_clear_report_state_changes() -> None:
    """Bulk addition attempts all items; empty mutations return False."""
    repository = Repository[_Item]()
    first = _Item("first")
    second = _Item("second")

    assert repository.add_all([]) is False
    assert repository.clear() is False
    assert repository.add_all([first, second]) is True
    assert list(repository) == [first, second]
    assert repository.clear() is True
    assert list(repository) == []
    assert repository.clear() is False


def test_repository_duplicate_additions_still_raise_without_rollback() -> None:
    """Bulk addition retains earlier insertions and stops at the first exception."""
    repository = Repository[_Item]()
    first = _Item("first")
    second = _Item("second")

    with pytest.raises(ValueError, match="already exists"):
        repository.add_all([first, _Item("first"), second])

    assert repository.get(first.id) is first
    assert repository.get(second.id) is None
    with pytest.raises(ValueError, match="already exists"):
        repository.add(first)
