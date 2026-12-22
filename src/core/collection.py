from abc import ABC
from typing import Generic, Iterator, Protocol, Self, TypeVar

from loguru import logger


class Identifiable(Protocol):
    """Objects stored in a repository must expose a stable string id."""

    @property
    def id(self: Self) -> str:
        """Return the stable identifier used as the repository key."""
        ...


RepositoryObject = TypeVar("RepositoryObject", bound=Identifiable)


class Repository(ABC, Generic[RepositoryObject]):
    """Repository for the collection."""

    def __init__(self: Self) -> None:
        """Initialize an empty repository keyed by object identifier."""
        self._repository: dict[str, RepositoryObject] = dict()

    def get(self: Self, id: str) -> RepositoryObject | None:
        """Get the item for the repository."""
        return self._repository.get(id, None)

    def add(self: Self, item: RepositoryObject) -> bool:
        """Add an item to the repository.

        Args:
            item: Instance to store under its identifier.

        Returns:
            ``True`` when the item is inserted.

        Raises:
            ValueError: If the identifier is already stored.
        """
        if item.id in self._repository:
            raise ValueError(f"Item with id {item.id} already exists")
        self._repository[item.id] = item
        logger.debug(
            "Repository item added",
            repository_type=self.__class__.__name__,
            item_id=item.id,
            item_count=len(self._repository),
        )
        return True

    def add_all(self: Self, items: list[RepositoryObject]) -> bool:
        """Add items in order without rolling back earlier insertions.

        Args:
            items: Instances to add.

        Returns:
            ``True`` if any insertion succeeds, otherwise ``False``, including
            empty input. Subclass rejections returning ``False`` do not stop
            later attempts.

        Raises:
            ValueError: If an addition raises; later items are not attempted.
        """
        added_count = 0
        for item in items:
            if self.add(item):
                added_count += 1
        logger.debug(
            "Repository items added",
            repository_type=self.__class__.__name__,
            added_count=added_count,
            item_count=len(self._repository),
        )
        return added_count > 0

    def remove(self: Self, item: RepositoryObject) -> bool:
        """Remove the exact owned instance from the repository.

        Args:
            item: Canonical stored instance to remove.

        Returns:
            ``True`` when the item is removed.

        Raises:
            ValueError: If the identifier is missing or belongs to another instance.
        """
        stored_item = self._repository.get(item.id)
        if stored_item is None:
            raise ValueError(f"Item with id {item.id} does not exist")
        if stored_item is not item:
            raise ValueError(
                f"Item with id {item.id} is not the stored repository instance"
            )
        self._repository.pop(item.id)
        logger.debug(
            "Repository item removed",
            repository_type=self.__class__.__name__,
            item_id=item.id,
            item_count=len(self._repository),
        )
        return True

    def clear(self: Self) -> bool:
        """Clear the in-memory collection.

        Returns:
            ``True`` if items were cleared, or ``False`` when already empty.
        """
        changed = bool(self._repository)
        self._repository.clear()
        logger.debug(
            "Repository cleared",
            repository_type=self.__class__.__name__,
            item_count=0,
        )
        return changed

    def __len__(self: Self) -> int:
        """Get the number of items in the repository."""
        return len(self._repository)

    def __iter__(self: Self) -> Iterator[RepositoryObject]:
        """Iterate over the items in the repository."""
        return iter(self._repository.values())

    def __contains__(self: Self, item: RepositoryObject) -> bool:
        """Return whether ``item`` is the exact instance stored for its id."""
        return self._repository.get(item.id) is item
