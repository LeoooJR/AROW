"""Reconcile physical phones and their current ADB connections."""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from typing import Iterable, TypeVar

from core.devices.phone import Phone
from core.devices.phone_repository import PhoneRepository
from core.devices.stable_key import FirstTierStableKey, StableKey
from logger import logger


@dataclass(frozen=True, slots=True)
class PhoneAdded:
    """Record a physical phone added to the canonical repository.

    Attributes:
        phone_id: Added physical-phone identity.
    """

    phone_id: str


@dataclass(frozen=True, slots=True)
class PhoneUpdated:
    """Record a canonical phone refreshed without changing identity.

    Attributes:
        phone_id: Updated physical-phone identity.
    """

    phone_id: str


@dataclass(frozen=True, slots=True)
class PhoneIdentityChanged:
    """Record a canonical phone changed to a new physical identity.

    Attributes:
        previous_phone_id: Physical identity before discovery enrichment.
        current_phone_id: Physical identity after discovery enrichment.
    """

    previous_phone_id: str
    current_phone_id: str


@dataclass(frozen=True, slots=True)
class PhoneRemoved:
    """Record a physical phone removed from the canonical repository.

    Attributes:
        phone_id: Removed physical-phone identity.
    """

    phone_id: str


@dataclass(frozen=True, slots=True)
class PhoneMerged:
    """Record a tracked phone absorbed by another canonical instance.

    Attributes:
        absorbed_phone_id: Previous identity of the absorbed phone.
        canonical_phone_id: Final identity of the surviving phone.
    """

    absorbed_phone_id: str
    canonical_phone_id: str


type PhoneReconciliationChange = (
    PhoneAdded | PhoneUpdated | PhoneIdentityChanged | PhoneRemoved | PhoneMerged
)


@dataclass(frozen=True, slots=True)
class PhoneReconciliationReport:
    """Describe repository changes as an ordered domain event journal.

    Attributes:
        changes: Reconciliation events in the order they occurred.
    """

    changes: tuple[PhoneReconciliationChange, ...] = ()

    @property
    def has_changes(self) -> bool:
        """Return whether reconciliation changed canonical phone state."""
        return bool(self.changes)

    @property
    def identity_changes(self) -> tuple[PhoneIdentityChanged, ...]:
        """Return physical identity changes in journal order."""
        return tuple(
            change
            for change in self.changes
            if isinstance(change, PhoneIdentityChanged)
        )

    @property
    def removals(self) -> tuple[PhoneRemoved, ...]:
        """Return physical-phone removals in journal order."""
        return tuple(
            change for change in self.changes if isinstance(change, PhoneRemoved)
        )

    @property
    def merges(self) -> tuple[PhoneMerged, ...]:
        """Return canonical phone absorptions in journal order."""
        return tuple(
            change for change in self.changes if isinstance(change, PhoneMerged)
        )


@dataclass(frozen=True, slots=True)
class PairingRegistration:
    """Describe the canonical phone registered after one successful pairing.

    Attributes:
        phone: Exact phone instance owned by the repository.
        identity_change: Identity promotion, if pairing changed its key.
    """

    phone: Phone
    identity_change: PhoneIdentityChanged | None = None


_ValueT = TypeVar("_ValueT")


def _first_nonblank(*values: str) -> str:
    """Return the first non-empty discovery value.

    Args:
        *values: Values in descending precedence order.

    Returns:
        The first truthy value, or an empty string when none exists.
    """
    return next((value for value in values if value), "")


def _first_defined(primary: _ValueT | None, fallback: _ValueT | None) -> _ValueT | None:
    """Return the first value that is not ``None``.

    Args:
        primary: Preferred value.
        fallback: Value used when ``primary`` is ``None``.

    Returns:
        ``primary`` when defined; otherwise ``fallback``.
    """
    return primary if primary is not None else fallback


def _tier_one_key(phone: Phone) -> FirstTierStableKey | None:
    """Return a phone's agreed Tier-1 identity when available.

    Args:
        phone: Phone whose stable key should be parsed.

    Returns:
        The Tier-1 key, or ``None`` for missing and Tier-2 keys.
    """
    parsed_descriptor = StableKey.from_value(phone.stable_key)
    parsed_identity = StableKey.from_value(phone.identity.value)
    descriptor_key = (
        parsed_descriptor if isinstance(parsed_descriptor, FirstTierStableKey) else None
    )
    identity_key = (
        parsed_identity if isinstance(parsed_identity, FirstTierStableKey) else None
    )
    if (
        descriptor_key is not None
        and identity_key is not None
        and descriptor_key != identity_key
    ):
        raise ValueError(
            f"Tier-1 identity conflict for phone {phone.id!r}: "
            f"{descriptor_key.value!r} disagrees with {identity_key.value!r}"
        )
    return descriptor_key or identity_key


@dataclass(frozen=True, slots=True)
class _DiscoverySnapshot:
    """Own normalized physical phones from one complete ADB observation.

    Attributes:
        phones: Grouped physical phones in deterministic discovery order.
        primary_observations: Original primary observation for each grouped phone.
        owners: Existing canonical owners of each grouped phone.
    """

    phones: tuple[Phone, ...]
    primary_observations: tuple[Phone, ...]
    owners: tuple[tuple[Phone, ...], ...]

    @classmethod
    def from_observations(
        cls,
        repository: PhoneRepository,
        phones: list[Phone],
    ) -> _DiscoverySnapshot:
        """Normalize raw observations into physical-phone aggregates.

        Args:
            repository: Canonical phones used to recognize endpoint ownership.
            phones: Raw phone observations returned by ADB discovery.

        Returns:
            A deterministic snapshot containing one aggregate per group.
        """
        latest_by_connection = cls._latest_by_connection(phones)
        observation_groups = cls._group_observations(
            repository,
            latest_by_connection,
        )
        ordered_groups = tuple(
            tuple(sorted(group, key=cls._observation_priority))
            for group, _ in observation_groups
        )
        return cls(
            phones=tuple(
                cls._merge_observation_group(group) for group in ordered_groups
            ),
            primary_observations=tuple(group[0] for group in ordered_groups),
            owners=tuple(owners for _, owners in observation_groups),
        )

    @staticmethod
    def _latest_by_connection(phones: list[Phone]) -> dict[str, Phone]:
        """Keep the last observation for each ADB connection identifier."""
        latest: dict[str, Phone] = {}
        for phone in phones:
            for connection in phone.connections:
                latest[connection.id] = phone
        return latest

    @classmethod
    def _group_observations(
        cls,
        repository: PhoneRepository,
        latest_by_connection: dict[str, Phone],
    ) -> tuple[tuple[tuple[Phone, ...], tuple[Phone, ...]], ...]:
        """Join all ownership and Tier-1 links, then validate every group."""
        observations = {id(phone): phone for phone in latest_by_connection.values()}
        parents = {observation_id: observation_id for observation_id in observations}
        first_by_owner: dict[int, int] = {}
        first_by_key: dict[FirstTierStableKey, int] = {}
        owners_by_observation: dict[int, dict[int, Phone]] = {
            observation_id: {} for observation_id in observations
        }
        stable_owners = repository.index_by_stable_identity()
        for connection_id, phone in latest_by_connection.items():
            observation_id = id(phone)
            tier_one = _tier_one_key(phone)
            if tier_one is not None:
                previous = first_by_key.setdefault(tier_one, observation_id)
                cls._join(parents, previous, observation_id)
            endpoint_owner = repository.get_by_connection_id(connection_id)
            stable_owner = stable_owners.get(tier_one) if tier_one is not None else None
            for owner in (endpoint_owner, stable_owner):
                if owner is None:
                    continue
                owners_by_observation[observation_id][id(owner)] = owner
                previous = first_by_owner.setdefault(id(owner), observation_id)
                cls._join(parents, previous, observation_id)

        grouped: dict[int, dict[int, Phone]] = {}
        grouped_owners: dict[int, dict[int, Phone]] = {}
        for phone in latest_by_connection.values():
            observation_id = id(phone)
            root = cls._root(parents, observation_id)
            grouped.setdefault(root, {})[observation_id] = phone
            grouped_owners.setdefault(root, {}).update(
                owners_by_observation[observation_id]
            )
        result = []
        for root, group in grouped.items():
            owners = grouped_owners[root]
            cls._validate_group(group.values(), owners.values())
            result.append((tuple(group.values()), tuple(owners.values())))
        return tuple(result)

    @staticmethod
    def _root(parents: dict[int, int], observation_id: int) -> int:
        """Resolve the representative of an evidence-connected observation."""
        while parents[observation_id] != observation_id:
            observation_id = parents[observation_id]
        return observation_id

    @classmethod
    def _join(cls, parents: dict[int, int], first: int, second: int) -> None:
        """Join observations linked by one strong identity signal."""
        parents[cls._root(parents, second)] = cls._root(parents, first)

    @staticmethod
    def _validate_group(observations: Iterable[Phone], owners: Iterable[Phone]) -> None:
        """Reject every contradictory Tier-1 or unsupported ownership group."""
        observed = tuple(observations)
        owned = tuple(owners)
        keys = {key for phone in observed if (key := _tier_one_key(phone)) is not None}
        owner_keys = {
            key for phone in owned if (key := _tier_one_key(phone)) is not None
        }
        all_keys = keys | owner_keys
        endpoints = sorted(
            connection.id for phone in observed for connection in phone.connections
        )
        if len(all_keys) > 1:
            conflict = "ownership conflict" if len(owned) > 1 else "identity conflict"
            raise ValueError(
                f"Tier-1 {conflict} for ADB connections {endpoints!r}: "
                f"{sorted(key.value for key in all_keys)!r}"
            )
        if len(owned) > 1 and not keys:
            raise ValueError(
                f"ADB ownership conflict for connections {endpoints!r}: "
                "multiple owners without observed Tier-1 identity"
            )
        if sum(not phone.identity.is_provisional for phone in owned) > 1:
            raise ValueError(
                f"Tier-1 ownership conflict for connections {endpoints!r}: "
                "multiple established canonical owners"
            )

    @classmethod
    def _merge_observation_group(cls, observations: tuple[Phone, ...]) -> Phone:
        """Merge one ordered observation group into its primary aggregate."""
        if len(observations) == 1:
            return observations[0]
        aggregate = deepcopy(observations[0])
        for observation in observations[1:]:
            cls._merge_observation(aggregate, observation)
        return aggregate

    @staticmethod
    def _observation_priority(phone: Phone) -> tuple[bool, str]:
        """Sort USB observations before Wi-Fi, then by endpoint identifier."""
        connection = phone.display_connection
        return connection.connectivity_type != "usb", connection.id

    @staticmethod
    def _merge_observation(aggregate: Phone, observation: Phone) -> None:
        """Merge one secondary observation into the primary aggregate."""
        for connection in observation.connections:
            aggregate.add_connection(connection)
        aggregate.apply_shell_enrichment(
            manufacturer=_first_nonblank(
                aggregate.manufacturer,
                observation.manufacturer,
            ),
            model=_first_nonblank(aggregate.model, observation.model),
            shell_device_name=_first_nonblank(
                aggregate.shell_device_name,
                observation.shell_device_name,
            ),
            os=_first_nonblank(aggregate.os, observation.os),
            android_api_level=_first_defined(
                aggregate.android_api_level,
                observation.android_api_level,
            ),
            hardware_serial=_first_nonblank(
                aggregate.hardware_serial,
                observation.hardware_serial,
            ),
        )


@dataclass(frozen=True, slots=True)
class _PhoneMatchEvidence:
    """Collect repository matches for one observed physical phone.

    Attributes:
        identity: Canonical phone found by physical identity.
        connection_owners: Distinct canonical owners of observed endpoints.
        stable_identity: Canonical phone found by a Tier-1 key.
    """

    identity: Phone | None
    connection_owners: tuple[Phone, ...]
    stable_identity: Phone | None

    @property
    def preferred(self) -> Phone | None:
        """Return the existing discovery-priority match, if any."""
        if self.identity is not None:
            return self.identity
        if len(self.connection_owners) == 1:
            return self.connection_owners[0]
        return self.stable_identity


class _CanonicalPhoneMatcher:
    """Share canonical lookup while claiming only full-snapshot matches."""

    def __init__(self, repository: PhoneRepository) -> None:
        """Capture canonical lookup indexes before repository mutations.

        Args:
            repository: Repository containing canonical phone instances.
        """
        self._repository = repository
        self._by_stable_identity = repository.index_by_stable_identity()
        self._unclaimed = {id(phone): phone for phone in repository}

    def claim(
        self, discovered: Phone, owners: tuple[Phone, ...] = ()
    ) -> tuple[Phone | None, tuple[Phone, ...]]:
        """Claim the strongest available canonical match.

        Args:
            discovered: Grouped discovery aggregate to match.

        Returns:
            The canonical survivor and any absorbed owners.
        """
        candidate = (
            self._choose_survivor(owners)
            if owners
            else self._agreed_candidate(discovered, "Discovery")
        )
        claimed = tuple(
            phone
            for phone in self._repository
            if any(phone is owner for owner in owners)
        )
        for phone in (*claimed, *((candidate,) if candidate is not None else ())):
            if id(phone) not in self._unclaimed:
                raise ValueError(
                    f"Discovery identity conflict for {discovered.id!r}: "
                    f"phone {phone.id!r} was claimed twice"
                )
        for phone in claimed:
            self._unclaimed.pop(id(phone))
        if candidate is not None:
            self._unclaimed.pop(id(candidate), None)
        return candidate, tuple(phone for phone in claimed if phone is not candidate)

    def _choose_survivor(self, owners: tuple[Phone, ...]) -> Phone:
        """Preserve established identity, selection, USB ownership, then order."""
        established = next(
            (phone for phone in owners if not phone.identity.is_provisional), None
        )
        if established is not None:
            return established
        selected = self._repository.working_device
        if selected is not None and any(phone is selected for phone in owners):
            return selected
        for phone in self._repository:
            if any(phone is owner for owner in owners) and any(
                connection.connectivity_type == "usb"
                for connection in phone.connections
            ):
                return phone
        return next(
            phone
            for phone in self._repository
            if any(phone is owner for owner in owners)
        )

    def pairing_match(self, paired: Phone) -> Phone | None:
        """Resolve a pairing only when all ownership evidence agrees.

        Args:
            paired: Freshly paired phone observation.

        Returns:
            The existing canonical phone, or ``None`` for a new handset.

        Raises:
            ValueError: If identity, endpoint, or Tier-1 evidence points to
                different canonical phones.
        """
        return self._agreed_candidate(paired, "Pairing")

    def _agreed_candidate(self, observed: Phone, operation: str) -> Phone | None:
        """Return a candidate only when all canonical lookup signals agree."""
        evidence = self._evidence(observed)
        matches = {
            id(phone): phone
            for phone in (
                evidence.identity,
                *evidence.connection_owners,
                evidence.stable_identity,
            )
            if phone is not None
        }
        if len(matches) > 1:
            raise ValueError(
                f"{operation} identity conflict for {observed.id!r}: identity "
                "and connections belong to different phones "
                f"({', '.join(phone.id for phone in matches.values())})"
            )
        return evidence.preferred

    def _evidence(self, observed: Phone) -> _PhoneMatchEvidence:
        """Gather physical, endpoint, and Tier-1 matches in one place."""
        owners = {
            id(owner): owner
            for connection in observed.connections
            if (owner := self._repository.get_by_connection_id(connection.id))
            is not None
        }
        stable_identity = _tier_one_key(observed)
        return _PhoneMatchEvidence(
            identity=self._repository.get(observed.identity.value),
            connection_owners=tuple(owners.values()),
            stable_identity=(
                self._by_stable_identity.get(stable_identity)
                if stable_identity is not None
                else None
            ),
        )

    @property
    def unclaimed_phones(self) -> tuple[Phone, ...]:
        """Return canonical phones absent from the discovery snapshot."""
        return tuple(self._unclaimed.values())


class _PhoneChangeJournal:
    """Record reconciliation outcomes using domain-specific events."""

    def __init__(self) -> None:
        """Initialize an empty ordered change journal."""
        self._changes: list[PhoneReconciliationChange] = []

    def record_added(self, phone: Phone) -> None:
        """Record a newly canonical phone."""
        self._changes.append(PhoneAdded(phone.id))

    def record_updated(self, phone: Phone) -> None:
        """Record a canonical phone changed without identity promotion."""
        self._changes.append(PhoneUpdated(phone.id))

    def record_identity_change(self, previous_phone_id: str, phone: Phone) -> None:
        """Record a canonical phone changed to a new physical identity."""
        self._changes.append(
            PhoneIdentityChanged(previous_phone_id, phone.identity.value)
        )

    def record_removed(self, phone: Phone) -> None:
        """Record a canonical phone removed after missing discovery."""
        self._changes.append(PhoneRemoved(phone.id))

    def record_merged(self, absorbed_id: str, survivor: Phone) -> None:
        """Record an owner absorbed into the surviving canonical phone."""
        self._changes.append(PhoneMerged(absorbed_id, survivor.id))

    def finish(self) -> PhoneReconciliationReport:
        """Freeze the ordered events into a public reconciliation report."""
        return PhoneReconciliationReport(tuple(self._changes))


class ReconciliationEngine:
    """Register incremental pairings or reconcile complete ADB snapshots.

    Discovery normalization, canonical matching, and outcome reporting are owned
    by focused collaborators so this class reads as the domain workflow.
    """

    @staticmethod
    def register_pairing(
        repository: PhoneRepository, paired: Phone
    ) -> PairingRegistration:
        """Register one paired phone without treating it as a full snapshot.

        Args:
            repository: Repository containing canonical phone instances.
            paired: Fresh phone produced by the pairing workflow.

        Returns:
            The canonical instance and any physical identity change.

        Raises:
            ValueError: If ownership evidence conflicts or registration fails.
        """
        canonical = _CanonicalPhoneMatcher(repository).pairing_match(paired)
        if canonical is None:
            if not repository.add(paired) or paired not in repository:
                raise ValueError("paired phone was not added to the repository")
            return PairingRegistration(paired)

        previous_id = canonical.id
        previous_connection_ids = tuple(
            connection.id for connection in canonical.connections
        )
        canonical.apply_pairing(paired)
        repository.reindex(
            canonical,
            old_identity=previous_id,
            old_connection_ids=previous_connection_ids,
        )
        identity_change = (
            PhoneIdentityChanged(previous_id, canonical.id)
            if previous_id != canonical.id
            else None
        )
        return PairingRegistration(canonical, identity_change)

    def reconcile(
        self,
        paired_devices: PhoneRepository,
        discovered_phones: list[Phone],
        *,
        validate_merge: Callable[[Phone, tuple[Phone, ...]], None] | None = None,
    ) -> PhoneReconciliationReport:
        """Reconcile one complete discovery snapshot with stored phones.

        Args:
            paired_devices: Repository containing canonical phone instances.
            discovered_phones: Fresh phone observations from ADB discovery.
            validate_merge: Optional model-side simulation preflight callback.

        Returns:
            An ordered semantic report of repository-visible changes.

        Raises:
            ValueError: If snapshot identity evidence conflicts or repository
                reindexing finds an identity or endpoint collision.
        """
        snapshot = _DiscoverySnapshot.from_observations(
            paired_devices,
            discovered_phones,
        )
        matcher = _CanonicalPhoneMatcher(paired_devices)
        journal = _PhoneChangeJournal()
        assignments = tuple(
            (discovered, primary, *matcher.claim(discovered, owners))
            for discovered, primary, owners in zip(
                snapshot.phones,
                snapshot.primary_observations,
                snapshot.owners,
                strict=True,
            )
        )
        for discovered, _, paired, absorbed in assignments:
            if paired is None or not absorbed:
                continue
            if validate_merge is not None:
                validate_merge(paired, absorbed)
            prepared = deepcopy(paired)
            prepared.apply_discovery(discovered, absorbed=absorbed)
            paired_devices.validate_consolidation(paired, absorbed, prepared)
        for discovered, primary, paired, absorbed in assignments:
            if paired is None and discovered is not primary:
                primary.apply_discovery(discovered)
                discovered = primary
            self._reconcile_phone(paired_devices, journal, discovered, paired, absorbed)
        self._remove_unclaimed_phones(paired_devices, matcher, journal)
        report = journal.finish()
        self._log_changes(report, snapshot, paired_devices)
        return report

    @staticmethod
    def _reconcile_phone(
        repository: PhoneRepository,
        journal: _PhoneChangeJournal,
        discovered: Phone,
        paired: Phone | None,
        absorbed: tuple[Phone, ...],
    ) -> None:
        """Add, retain, or update one grouped discovery aggregate."""
        if paired is None:
            if repository.add(discovered):
                journal.record_added(discovered)
            return
        previous_phone_id = paired.identity.value
        previous_connection_ids = tuple(
            connection.id for connection in paired.connections
        )
        changed = paired.apply_discovery(discovered, absorbed=absorbed)
        if absorbed:
            absorbed_ids = tuple(phone.id for phone in absorbed)
            repository.consolidate(paired, absorbed)
            if previous_phone_id != paired.id:
                journal.record_identity_change(previous_phone_id, paired)
            for absorbed_id in absorbed_ids:
                journal.record_merged(absorbed_id, paired)
            return
        if not changed:
            return
        repository.reindex(
            paired,
            old_identity=previous_phone_id,
            old_connection_ids=previous_connection_ids,
        )
        if previous_phone_id == paired.identity.value:
            journal.record_updated(paired)
            return
        journal.record_identity_change(previous_phone_id, paired)

    @staticmethod
    def _remove_unclaimed_phones(
        repository: PhoneRepository,
        matcher: _CanonicalPhoneMatcher,
        journal: _PhoneChangeJournal,
    ) -> None:
        """Remove and record canonical phones absent from discovery."""
        for phone in matcher.unclaimed_phones:
            if repository.remove(phone):
                journal.record_removed(phone)

    @staticmethod
    def _log_changes(
        report: PhoneReconciliationReport,
        snapshot: _DiscoverySnapshot,
        repository: PhoneRepository,
    ) -> None:
        """Log one summary when reconciliation changed canonical state."""
        if report.has_changes:
            logger.info(
                "Paired devices reconciled",
                discovered_count=len(snapshot.phones),
                paired_count=len(repository),
            )
