"""Canonical phone ownership and ADB endpoint indexes."""

from __future__ import annotations

from typing import Iterable, Iterator

from loguru import logger

from core.devices.phone import Phone
from core.devices.stable_key import FirstTierStableKey, StableKey


class PhoneRepository:
    """Own physical phones and index every current ADB connection.

    Membership and mutation are identity-safe: only the exact stored ``Phone``
    instance is considered owned.
    """

    def __init__(self) -> None:
        """Initialize an empty repository without a working phone."""
        self._phones: dict[str, Phone] = {}
        self._connections: dict[str, Phone] = {}
        self._working_device: Phone | None = None

    def get(self, phone_id: str) -> Phone | None:
        """Resolve a physical identity to its canonical phone instance.

        Args:
            phone_id: Serialized physical-phone identity.

        Returns:
            The stored phone, or ``None`` when the identity is unknown.
        """
        return self._phones.get(phone_id)

    def get_by_connection_id(self, connection_id: str) -> Phone | None:
        """Resolve an ADB endpoint to its owning canonical phone.

        Args:
            connection_id: ADB endpoint identifier.

        Returns:
            The owning phone, or ``None`` when the endpoint is unknown.
        """
        return self._connections.get(connection_id)

    @property
    def working_device(self) -> Phone | None:
        """Return the currently selected canonical phone."""
        return self._working_device

    @working_device.setter
    def working_device(self, device: Phone | None) -> None:
        """Select an owned phone or clear the selection.

        Args:
            device: Exact stored instance to select, or ``None`` to clear it.

        Raises:
            ValueError: If ``device`` is not the exact stored instance.
        """
        if device is not None and device not in self:
            raise ValueError(
                f"Phone with identity {device.identity.value} is not in repository"
            )
        self._working_device = device

    def add(self, item: Phone) -> bool:
        """Add a phone when its identity and endpoints are unclaimed.

        Rejected duplicates are logged and leave repository state unchanged.

        Args:
            item: Phone instance to own.

        Returns:
            ``True`` if inserted, or ``False`` for an identity or endpoint collision.
        """
        identity = item.identity.value
        if identity in self._phones:
            logger.error("Phone could not be added to repository", phone_id=identity)
            return False
        duplicate = next(
            (item.id for item in item.connections if item.id in self._connections), None
        )
        if duplicate is not None:
            logger.error(
                "Phone could not be added to repository", connection_id=duplicate
            )
            return False
        self._phones[identity] = item
        for connection in item.connections:
            self._connections[connection.id] = item
        if self._working_device is None:
            self._working_device = item
        return True

    def add_all(self, items: list[Phone]) -> bool:
        """Attempt to add each phone in order.

        Args:
            items: Phone instances to add.

        Returns:
            ``True`` if any insertion succeeded, otherwise ``False``. Every item
            is attempted, without rolling back successful insertions.
        """
        changed = False
        for item in items:
            if self.add(item):
                changed = True
        return changed

    def remove(self, item: Phone) -> bool:
        """Remove an exact owned instance and all of its endpoint indexes.

        Rejected instances are logged and leave repository state unchanged.

        Args:
            item: Exact canonical instance to remove.

        Returns:
            ``True`` if removed, or ``False`` if the exact instance is not owned.
        """
        if self._phones.get(item.identity.value) is not item:
            logger.error(
                "Phone could not be removed from repository",
                phone_id=item.identity.value,
            )
            return False
        self._phones.pop(item.identity.value)
        for connection_id, owner in list(self._connections.items()):
            if owner is item:
                self._connections.pop(connection_id)
        if self._working_device is item:
            self._working_device = None
        return True

    def reindex(
        self,
        item: Phone,
        *,
        old_identity: str,
        old_connection_ids: Iterable[str],
    ) -> None:
        """Atomically refresh indexes after mutating a canonical phone.

        Args:
            item: Exact stored phone instance whose indexes changed.
            old_identity: Identity under which the phone is currently stored.
            old_connection_ids: Endpoint identifiers indexed before mutation.

        Raises:
            ValueError: If the phone is not owned under ``old_identity`` or its
                new identity or endpoints collide with another phone.
        """
        if self._phones.get(old_identity) is not item:
            raise ValueError("phone is not owned under its previous identity")
        new_identity = item.identity.value
        owner = self._phones.get(new_identity)
        if owner is not None and owner is not item:
            raise ValueError(f"phone identity {new_identity!r} already exists")
        for connection in item.connections:
            owner = self._connections.get(connection.id)
            if owner is not None and owner is not item:
                raise ValueError(f"ADB connection {connection.id!r} already exists")
        self._phones.pop(old_identity)
        for connection_id in old_connection_ids:
            if self._connections.get(connection_id) is item:
                self._connections.pop(connection_id)
        self._phones[new_identity] = item
        for connection in item.connections:
            self._connections[connection.id] = item

    def index_by_stable_identity(self) -> dict[FirstTierStableKey, Phone]:
        """Index canonical phones by collision-resistant Tier-1 identity.

        Returns:
            The first stored phone for each parsed Tier-1 stable key. Tier-2
            fingerprints and missing keys are excluded.
        """
        indexed: dict[FirstTierStableKey, Phone] = {}
        for phone in self:
            stable_identity = StableKey.from_value(phone.stable_key)
            if isinstance(stable_identity, FirstTierStableKey):
                indexed.setdefault(stable_identity, phone)
        return indexed

    def clear(self) -> bool:
        """Remove all phones, endpoint indexes, and working-device state.

        Returns:
            ``True`` if any repository state was cleared, otherwise ``False``.
        """
        changed = bool(
            self._phones or self._connections or self._working_device is not None
        )
        self._phones.clear()
        self._connections.clear()
        self._working_device = None
        return changed

    def __len__(self) -> int:
        """Return the number of owned physical phones."""
        return len(self._phones)

    def __iter__(self) -> Iterator[Phone]:
        """Iterate over canonical phones in insertion order."""
        return iter(self._phones.values())

    def __contains__(self, item: Phone) -> bool:
        """Return whether ``item`` is the exact canonical stored instance.

        Args:
            item: Phone instance to test for ownership.

        Returns:
            ``True`` only when the repository stores ``item`` under its identity.
        """
        return self._phones.get(item.identity.value) is item
