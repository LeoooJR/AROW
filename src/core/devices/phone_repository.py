"""Canonical phone ownership and ADB endpoint indexes."""

from __future__ import annotations

from typing import Iterable, Self

from loguru import logger

from core.collection import Repository
from core.devices.phone import Phone
from core.devices.stable_key import FirstTierStableKey, StableKey


class PhoneRepository(Repository[Phone]):
    """Own physical phones and index every current ADB connection.

    Membership and mutation are identity-safe: only the exact stored ``Phone``
    instance is considered owned.
    """

    def __init__(self: Self) -> None:
        """Initialize an empty repository without a working phone."""
        super().__init__()
        self._connections: dict[str, Phone] = {}
        self._working_device: Phone | None = None

    def get(self: Self, phone_id: str) -> Phone | None:
        """Resolve a physical identity to its canonical phone instance.

        Args:
            phone_id: Serialized physical-phone identity.

        Returns:
            The stored phone, or ``None`` when the identity is unknown.
        """
        return self._repository.get(phone_id)

    def get_by_connection_id(self: Self, connection_id: str) -> Phone | None:
        """Resolve an ADB endpoint to its owning canonical phone.

        Args:
            connection_id: ADB endpoint identifier.

        Returns:
            The owning phone, or ``None`` when the endpoint is unknown.
        """
        return self._connections.get(connection_id)

    @property
    def working_device(self: Self) -> Phone | None:
        """Return the currently selected canonical phone."""
        return self._working_device

    @working_device.setter
    def working_device(self: Self, device: Phone | None) -> None:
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

    def add(self: Self, item: Phone) -> bool:
        """Add a phone when its identity and endpoints are unclaimed.

        Rejected duplicates are logged and leave repository state unchanged.

        Args:
            item: Phone instance to own.

        Returns:
            ``True`` if inserted, or ``False`` for an identity or endpoint collision.
        """
        identity = item.identity.value
        if identity in self._repository:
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
        self._repository[identity] = item
        for connection in item.connections:
            self._connections[connection.id] = item
        if self._working_device is None:
            self._working_device = item
        return True

    def add_all(self: Self, items: list[Phone]) -> bool:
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

    def remove(self: Self, item: Phone) -> bool:
        """Remove an exact owned instance and all of its endpoint indexes.

        Rejected instances are logged and leave repository state unchanged.

        Args:
            item: Exact canonical instance to remove.

        Returns:
            ``True`` if removed, or ``False`` if the exact instance is not owned.
        """
        if self._repository.get(item.identity.value) is not item:
            logger.error(
                "Phone could not be removed from repository",
                phone_id=item.identity.value,
            )
            return False
        self._repository.pop(item.identity.value)
        for connection_id, owner in list(self._connections.items()):
            if owner is item:
                self._connections.pop(connection_id)
        if self._working_device is item:
            self._working_device = None
        return True

    def reindex(
        self: Self,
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
        if self._repository.get(old_identity) is not item:
            raise ValueError("phone is not owned under its previous identity")
        new_identity = item.identity.value
        owner = self._repository.get(new_identity)
        if owner is not None and owner is not item:
            raise ValueError(f"phone identity {new_identity!r} already exists")
        for connection in item.connections:
            owner = self._connections.get(connection.id)
            if owner is not None and owner is not item:
                raise ValueError(f"ADB connection {connection.id!r} already exists")
        self._repository.pop(old_identity)
        for connection_id in old_connection_ids:
            if self._connections.get(connection_id) is item:
                self._connections.pop(connection_id)
        self._repository[new_identity] = item
        for connection in item.connections:
            self._connections[connection.id] = item

    def validate_consolidation(
        self: Self, survivor: Phone, absorbed: tuple[Phone, ...], result: Phone
    ) -> None:
        """Check that one prepared merge can replace exactly its current owners.

        Args:
            survivor: Existing canonical instance to retain.
            absorbed: Other exact owned instances to remove.
            result: Prepared post-discovery state of the survivor.

        Raises:
            ValueError: If ownership changed or a proposed index belongs to an
                unrelated phone.
        """
        owners = (survivor, *absorbed)
        if len({id(phone) for phone in owners}) != len(owners):
            raise ValueError("consolidation owners must be distinct")
        for phone in owners:
            if not any(stored is phone for stored in self._repository.values()):
                raise ValueError(f"phone {phone.id!r} is not owned for consolidation")
        identity_owner = self._repository.get(result.id)
        if identity_owner is not None and all(
            identity_owner is not phone for phone in owners
        ):
            raise ValueError(f"phone identity {result.id!r} already exists")
        for connection in result.connections:
            endpoint_owner = self._connections.get(connection.id)
            if endpoint_owner is not None and all(
                endpoint_owner is not phone for phone in owners
            ):
                raise ValueError(f"ADB connection {connection.id!r} already exists")

    def consolidate(self: Self, survivor: Phone, absorbed: tuple[Phone, ...]) -> None:
        """Atomically replace validated owners with one updated canonical phone.

        Args:
            survivor: Updated canonical instance that remains owned.
            absorbed: Other exact instances removed by this merge.

        Raises:
            ValueError: If ownership or any resulting index is invalid.
        """
        self.validate_consolidation(survivor, absorbed, survivor)
        owners = (survivor, *absorbed)
        updated: dict[str, Phone] = {}
        for key, phone in self._repository.items():
            if phone is survivor:
                updated[survivor.id] = survivor
            elif all(phone is not absorbed_phone for absorbed_phone in absorbed):
                updated[key] = phone
        self._repository.clear()
        self._repository.update(updated)
        for connection_id, owner in tuple(self._connections.items()):
            if any(owner is phone for phone in owners):
                self._connections.pop(connection_id)
        for connection in survivor.connections:
            self._connections[connection.id] = survivor
        if any(self._working_device is phone for phone in absorbed):
            self._working_device = survivor

    def index_by_stable_identity(self: Self) -> dict[FirstTierStableKey, Phone]:
        """Index canonical phones by collision-resistant Tier-1 identity.

        Returns:
            The first stored phone for each parsed Tier-1 stable key. Tier-2
            fingerprints and missing keys are excluded.
        """
        indexed: dict[FirstTierStableKey, Phone] = {}
        for phone in self:
            stable_identity = StableKey.from_value(phone.identity.value)
            if not isinstance(stable_identity, FirstTierStableKey):
                stable_identity = StableKey.from_value(phone.stable_key)
            if isinstance(stable_identity, FirstTierStableKey):
                indexed.setdefault(stable_identity, phone)
        return indexed

    def clear(self: Self) -> bool:
        """Remove all phones, endpoint indexes, and working-device state.

        Returns:
            ``True`` if any repository state was cleared, otherwise ``False``.
        """
        changed = bool(
            self._repository or self._connections or self._working_device is not None
        )
        self._repository.clear()
        self._connections.clear()
        self._working_device = None
        return changed

    def __contains__(self: Self, item: Phone) -> bool:
        """Return whether ``item`` is the exact canonical stored instance.

        Args:
            item: Phone instance to test for ownership.

        Returns:
            ``True`` only when the repository stores ``item`` under its identity.
        """
        return self._repository.get(item.identity.value) is item
