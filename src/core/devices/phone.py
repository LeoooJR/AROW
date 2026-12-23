"""Physical Android phone aggregate and descriptor snapshots."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from typing import Iterable, Self, cast

from core.adb.adb_connection import AdbConnection
from core.devices.base import Device, DeviceDescriptor
from core.devices.stable_key import (
    FirstTierStableKey,
    StableKey,
    compute_phone_stable_key,
)

DEFAULT_PHONE_DISPLAY_NAME = "Android device"
_PHONE_DISPLAY_ID_TAIL_LEN = 8
_PROVISIONAL_PHONE_ID_PREFIX = "phone:v1:provisional:"


def _adb_connection_id_is_human_readable(connection_id: str) -> bool:
    """Return whether an ADB id is suitable for direct display.

    Args:
        connection_id: ADB endpoint identifier to inspect.

    Returns:
        ``True`` for concise USB or emulator identifiers; otherwise ``False``.
        For example, ``emulator-5554`` and ``USB123456`` return ``True``, while
        mDNS service identifiers and long opaque ids return ``False``.
    """
    cid = connection_id.strip()
    return bool(cid) and (
        cid.startswith("emulator-") or ("." not in cid and len(cid) <= 24)
    )


def _derive_phone_display_name(
    *,
    connection_id: str,
    shell_device_name: str,
    manufacturer: str,
    model: str,
    product: str,
    device: str,
) -> str:
    """Derive the best available human-readable physical-phone name.

    Args:
        connection_id: Endpoint identifier used as the final naming fallback.
        shell_device_name: Friendly name read from Android properties.
        manufacturer: Hardware manufacturer name.
        model: Hardware model name.
        product: Product identifier from ADB discovery.
        device: Device codename from ADB discovery.

    Returns:
        A normalized name selected by display precedence.
    """
    manufacturer = manufacturer.strip()
    model = model.strip()
    candidates = (
        shell_device_name.strip(),
        f"{manufacturer} {model}" if manufacturer and model else "",
        model,
        product.strip(),
        device.strip(),
    )
    name = next((candidate for candidate in candidates if candidate), None)
    if name is not None:
        return name

    connection_id = connection_id.strip()
    if _adb_connection_id_is_human_readable(connection_id):
        return connection_id
    if len(connection_id) > _PHONE_DISPLAY_ID_TAIL_LEN:
        return f"{DEFAULT_PHONE_DISPLAY_NAME} ({connection_id[-_PHONE_DISPLAY_ID_TAIL_LEN:]})"
    return connection_id or DEFAULT_PHONE_DISPLAY_NAME


def _derive_stable_key_value(
    *,
    hardware_serial: str,
    product: str,
    model: str,
    manufacturer: str,
    fingerprint_when_no_serial: bool = False,
) -> str:
    """Derive the serialized stable key from physical metadata.

    Args:
        hardware_serial: Tier-1 hardware serial, when known.
        product: Product identifier used by Tier-2 fingerprinting.
        model: Model name used by Tier-2 fingerprinting.
        manufacturer: Manufacturer used by Tier-2 fingerprinting.
        fingerprint_when_no_serial: Whether to produce a Tier-2 fallback when
            the hardware serial is unavailable.

    Returns:
        The serialized stable key, or an empty string when no key is available.
    """
    stable_key = compute_phone_stable_key(
        hardware_serial=hardware_serial or None,
        product=product,
        model=model,
        manufacturer=manufacturer.strip() or None,
        fingerprint_when_no_serial=fingerprint_when_no_serial,
    )
    return stable_key.value if stable_key is not None else ""


@dataclass(frozen=True, slots=True)
class PhoneIdentity:
    """Immutable physical-phone identity used outside the transport layer.

    Attributes:
        value: Non-empty serialized physical identity.
    """

    value: str

    def __post_init__(self: Self) -> None:
        """Normalize and validate the serialized identity.

        Raises:
            ValueError: If the identity is blank after normalization.
        """
        normalized = self.value.strip()
        if not normalized:
            raise ValueError("phone identity must not be blank")
        object.__setattr__(self, "value", normalized)

    @classmethod
    def provisional(cls: type[Self]) -> PhoneIdentity:
        """Create a process-independent provisional physical identity.

        Returns:
            A UUID-backed identity awaiting Tier-1 enrichment.
        """
        return cls(f"{_PROVISIONAL_PHONE_ID_PREFIX}{uuid.uuid4().hex}")

    @classmethod
    def from_stable_key(cls: type[Self], stable_key: str) -> PhoneIdentity | None:
        """Create a physical identity from a collision-resistant stable key.

        Args:
            stable_key: Serialized stable-key value to parse.

        Returns:
            A physical identity for a Tier-1 key, or ``None`` for missing,
            malformed, or Tier-2 keys.
        """
        parsed = StableKey.from_value(stable_key)
        return cls(parsed.value) if isinstance(parsed, FirstTierStableKey) else None

    @property
    def is_provisional(self: Self) -> bool:
        """Return whether this identity is awaiting Tier-1 enrichment."""
        return self.value.startswith(_PROVISIONAL_PHONE_ID_PREFIX)


@dataclass(frozen=True, match_args=True)
class PhoneDescriptor(DeviceDescriptor):
    """Physical metadata shared by all connections to a phone.

    Attributes:
        product: Product identifier reported by ADB discovery.
        model: Commercial hardware model.
        device: Android device codename.
        hardware_serial: Hardware serial used for Tier-1 identity.
        stable_key: Serialized stable identity derived from physical metadata.
        manufacturer: Hardware manufacturer.
        android_api_level: Android SDK API level, when known.
        shell_device_name: Friendly name reported by Android properties.
    """

    __hash__ = None

    product: str = ""
    model: str = ""
    device: str = ""
    hardware_serial: str = ""
    stable_key: str = ""
    manufacturer: str = ""
    android_api_level: int | None = None
    shell_device_name: str = ""


class Phone(Device[PhoneDescriptor]):
    """Mutable physical-phone aggregate backed by immutable snapshots."""

    def __init__(
        self: Self,
        connection: AdbConnection,
        *,
        identity: PhoneIdentity | None = None,
        name: str | None = None,
        os: str | None = None,
        device: str | None = None,
        product: str | None = None,
        model: str | None = None,
        hardware_serial: str | None = None,
        manufacturer: str | None = None,
        android_api_level: int | None = None,
    ) -> None:
        """Initialize a physical phone from one observed ADB connection.

        Args:
            connection: Initial ADB endpoint observation.
            identity: Existing physical identity, or ``None`` to derive one.
            name: Legacy fallback name used as the device codename.
            os: Android release string.
            device: Android device codename reported by discovery.
            product: Product identifier reported by discovery.
            model: Commercial hardware model.
            hardware_serial: Hardware serial reported by Android properties.
            manufacturer: Hardware manufacturer.
            android_api_level: Android SDK API level, when known.
        """
        serial = (hardware_serial or "").strip()
        if serial.casefold() == "unknown":
            serial = ""
        self._identity = (
            identity if identity is not None else PhoneIdentity.provisional()
        )
        self._connections: tuple[AdbConnection, ...] = (connection,)
        self._preferred_connection_id = self._choose_target_connection_id()
        descriptor = PhoneDescriptor(
            name="",
            os=os or "",
            product=product or "",
            model=model or "",
            device=(device or name or "").strip(),
            hardware_serial=serial,
            manufacturer=manufacturer or "",
            android_api_level=android_api_level,
        )
        super().__init__(descriptor=descriptor)
        self._commit_metadata(descriptor, fingerprint_when_no_serial=False)

    @property
    def identity(self: Self) -> PhoneIdentity:
        """Return the immutable physical-phone identity."""
        return self._identity

    @property
    def id(self: Self) -> str:
        """Return the physical identity used by repositories and UI payloads."""
        return self._identity.value

    @property
    def connections(self: Self) -> tuple[AdbConnection, ...]:
        """Return all current ADB connection snapshots in identifier order."""
        return self._connections

    @property
    def preferred_connection_id(self: Self) -> str | None:
        """Return the explicitly preferred active ADB endpoint identifier."""
        return self._preferred_connection_id

    @property
    def target_connection(self: Self) -> AdbConnection | None:
        """Return the active connection selected for ADB commands, if any."""
        if self._preferred_connection_id is not None:
            preferred = self.connection_by_id(self._preferred_connection_id)
            if preferred is not None and preferred.is_active:
                return preferred
        target_id = self._choose_target_connection_id()
        return self.connection_by_id(target_id) if target_id is not None else None

    @property
    def display_connection(self: Self) -> AdbConnection:
        """Return the connection used for human-readable aggregate presentation."""
        return (
            self.target_connection
            or sorted(self._connections, key=lambda connection: connection.id)[0]
        )

    def connection_by_id(self: Self, connection_id: str) -> AdbConnection | None:
        """Find a connection owned by this phone.

        Args:
            connection_id: ADB endpoint identifier to resolve.

        Returns:
            The matching connection snapshot, or ``None`` when it is not owned.
        """
        normalized = connection_id.strip()
        return next(
            (
                connection
                for connection in self._connections
                if connection.id == normalized
            ),
            None,
        )

    def select_connection(self: Self, connection_id: str) -> None:
        """Select an active owned connection for subsequent ADB commands.

        Args:
            connection_id: ADB endpoint identifier to prefer.

        Raises:
            ValueError: If the connection is not owned or is not active.
        """
        connection = self.connection_by_id(connection_id)
        if connection is None:
            raise ValueError(f"ADB connection {connection_id!r} is not owned by phone")
        if not connection.is_active:
            raise ValueError(f"ADB connection {connection_id!r} is not active")
        self._preferred_connection_id = connection.id
        self._descriptor = self._with_derived_name(self._descriptor)

    def _choose_target_connection_id(self: Self) -> str | None:
        """Choose the deterministic USB-first active connection identifier."""
        active = sorted(
            (connection for connection in self._connections if connection.is_active),
            key=lambda connection: (
                connection.connectivity_type != "usb",
                connection.id,
            ),
        )
        return active[0].id if active else None

    def _with_derived_name(self: Self, descriptor: PhoneDescriptor) -> PhoneDescriptor:
        """Return a descriptor with its display name recomputed.

        Args:
            descriptor: Metadata snapshot whose derived name must be refreshed.

        Returns:
            A new descriptor containing the best human-readable name.
        """
        return replace(
            descriptor,
            name=_derive_phone_display_name(
                connection_id=self.display_connection.id,
                shell_device_name=descriptor.shell_device_name,
                manufacturer=descriptor.manufacturer,
                model=descriptor.model,
                product=descriptor.product,
                device=descriptor.device,
            ),
        )

    def _commit_metadata(
        self: Self,
        descriptor: PhoneDescriptor,
        *,
        fingerprint_when_no_serial: bool = True,
    ) -> None:
        """Install one metadata snapshot with derived identity and display name.

        Args:
            descriptor: Candidate physical metadata after an aggregate update.
            fingerprint_when_no_serial: Whether an enriched phone may receive a
                Tier-2 descriptive key without a hardware serial.
        """
        stable_key = _derive_stable_key_value(
            hardware_serial=descriptor.hardware_serial,
            product=descriptor.product,
            model=descriptor.model,
            manufacturer=descriptor.manufacturer,
            fingerprint_when_no_serial=fingerprint_when_no_serial,
        )
        tier_one_identity = PhoneIdentity.from_stable_key(stable_key)
        if tier_one_identity is not None:
            self._identity = tier_one_identity
        self._descriptor = self._with_derived_name(
            replace(descriptor, stable_key=stable_key)
        )

    @property
    def product(self: Self) -> str:
        """Return the ADB product identifier."""
        return self._descriptor.product

    @property
    def os(self: Self) -> str:
        """Return the Android release string."""
        return self._descriptor.os

    @os.setter
    def os(self: Self, value: str) -> None:
        """Replace the Android release when ``value`` is non-blank.

        Args:
            value: Android release string to normalize and apply.
        """
        normalized = value.strip()
        if normalized:
            self._descriptor = replace(self._descriptor, os=normalized)

    @property
    def model(self: Self) -> str:
        """Return the commercial hardware model."""
        return self._descriptor.model

    @model.setter
    def model(self: Self, value: str) -> None:
        """Replace a non-blank model and refresh derived identity metadata.

        Args:
            value: Model name to normalize and apply.
        """
        normalized = value.strip()
        if normalized:
            self._replace_identity_metadata(model=normalized)

    @property
    def stable_key(self: Self) -> str:
        """Return the serialized physical stable key."""
        return self._descriptor.stable_key

    @property
    def hardware_serial(self: Self) -> str:
        """Return the normalized hardware serial."""
        return self._descriptor.hardware_serial

    @hardware_serial.setter
    def hardware_serial(self: Self, value: str) -> None:
        """Replace the serial without discarding a known value for an unknown one.

        Args:
            value: Hardware serial to normalize and apply.
        """
        normalized = value.strip()
        if not normalized or normalized.casefold() == "unknown":
            if self.hardware_serial:
                return
            normalized = ""
        self._replace_identity_metadata(hardware_serial=normalized)

    @property
    def manufacturer(self: Self) -> str:
        """Return the hardware manufacturer."""
        return self._descriptor.manufacturer

    @manufacturer.setter
    def manufacturer(self: Self, value: str) -> None:
        """Replace a non-blank manufacturer and refresh derived metadata.

        Args:
            value: Manufacturer name to normalize and apply.
        """
        normalized = value.strip()
        if normalized:
            self._replace_identity_metadata(manufacturer=normalized)

    @property
    def android_api_level(self: Self) -> int | None:
        """Return the Android SDK API level, when known."""
        return self._descriptor.android_api_level

    @android_api_level.setter
    def android_api_level(self: Self, value: int | None) -> None:
        """Replace the Android SDK API level when one is provided.

        Args:
            value: API level to apply, or ``None`` to preserve current state.
        """
        if value is not None:
            self._descriptor = replace(self._descriptor, android_api_level=value)

    @property
    def shell_device_name(self: Self) -> str:
        """Return the friendly device name reported by Android properties."""
        return self._descriptor.shell_device_name

    @shell_device_name.setter
    def shell_device_name(self: Self, value: str) -> None:
        """Replace the friendly device name and recompute the display name.

        Args:
            value: Friendly name to normalize and apply. A blank value clears it.
        """
        self._descriptor = self._with_derived_name(
            replace(self._descriptor, shell_device_name=value.strip())
        )

    def _replace_identity_metadata(
        self: Self,
        *,
        hardware_serial: str | None = None,
        manufacturer: str | None = None,
        model: str | None = None,
    ) -> None:
        """Replace identity inputs and recompute derived metadata once.

        Args:
            hardware_serial: Replacement serial, or ``None`` to preserve it.
            manufacturer: Replacement manufacturer, or ``None`` to preserve it.
            model: Replacement model, or ``None`` to preserve it.
        """
        updated = replace(
            self._descriptor,
            hardware_serial=(
                self.hardware_serial if hardware_serial is None else hardware_serial
            ),
            manufacturer=(self.manufacturer if manufacturer is None else manufacturer),
            model=self.model if model is None else model,
        )
        self._commit_metadata(updated)

    def apply_shell_enrichment(
        self: Self,
        *,
        manufacturer: str,
        model: str,
        shell_device_name: str,
        os: str,
        android_api_level: int | None,
        hardware_serial: str,
    ) -> None:
        """Atomically apply normalized Android shell properties.

        Blank enrichment values preserve existing metadata except for the friendly
        device name, which may be cleared. Derived identity and display state are
        recomputed once after all inputs have been merged.

        Args:
            manufacturer: Hardware manufacturer reported by Android properties.
            model: Commercial model reported by Android properties.
            shell_device_name: Friendly device name, which may be blank.
            os: Android release string.
            android_api_level: Android SDK API level, or ``None`` when unknown.
            hardware_serial: Hardware serial; blank and ``"unknown"`` preserve a
                previously known serial.
        """
        current = self._descriptor
        serial = hardware_serial.strip()
        if not serial or serial.casefold() == "unknown":
            serial = current.hardware_serial
        updated = replace(
            current,
            manufacturer=manufacturer.strip() or current.manufacturer,
            model=model.strip() or current.model,
            shell_device_name=shell_device_name.strip(),
            os=os.strip() or current.os,
            android_api_level=(
                android_api_level
                if android_api_level is not None
                else current.android_api_level
            ),
            hardware_serial=serial,
        )
        self._commit_metadata(updated)

    def add_connection(self: Self, connection: AdbConnection) -> None:
        """Add or replace one ADB connection snapshot by endpoint identifier.

        Args:
            connection: Immutable endpoint snapshot to attach to this phone.
        """
        by_id = {item.id: item for item in self._connections}
        by_id[connection.id] = connection
        self._connections = tuple(by_id[key] for key in sorted(by_id))
        if self._preferred_connection_id is None:
            self._preferred_connection_id = self._choose_target_connection_id()
        self._descriptor = self._with_derived_name(self._descriptor)

    @staticmethod
    def _merge_pairing_connections(
        current: tuple[AdbConnection, ...],
        incoming: tuple[AdbConnection, ...],
    ) -> tuple[AdbConnection, ...]:
        """Merge paired endpoints while retaining the newest active timestamp."""
        by_id = {connection.id: connection for connection in current}
        for connection in incoming:
            previous = by_id.get(connection.id)
            previous_time = previous.last_connection if previous is not None else None
            incoming_time = connection.last_connection
            if previous_time is not None and (
                incoming_time is None or previous_time > incoming_time
            ):
                connection = replace(connection, last_connection=previous_time)
            by_id[connection.id] = connection
        return tuple(by_id[key] for key in sorted(by_id))

    @staticmethod
    def _merge_pairing_metadata(
        current: PhoneDescriptor, incoming: PhoneDescriptor
    ) -> PhoneDescriptor:
        """Prefer nonblank pairing enrichment over current physical metadata."""
        return replace(
            current,
            product=incoming.product or current.product,
            device=incoming.device or current.device,
            manufacturer=incoming.manufacturer or current.manufacturer,
            model=incoming.model or current.model,
            shell_device_name=(incoming.shell_device_name or current.shell_device_name),
            os=incoming.os or current.os,
            android_api_level=(
                incoming.android_api_level
                if incoming.android_api_level is not None
                else current.android_api_level
            ),
            hardware_serial=incoming.hardware_serial or current.hardware_serial,
        )

    def _retain_or_choose_active_connection(self: Self) -> None:
        """Keep an active preference or choose the best remaining endpoint."""
        preferred = self.connection_by_id(self._preferred_connection_id or "")
        if preferred is None or not preferred.is_active:
            self._preferred_connection_id = self._choose_target_connection_id()

    def apply_pairing(self: Self, paired: Phone) -> None:
        """Merge a successful pairing observation without pruning other endpoints.

        Blank pairing metadata preserves the canonical value. An inactive
        observation of an existing endpoint retains its last active timestamp.

        Args:
            paired: Newly paired observation of this physical handset.

        Raises:
            ValueError: If pairing reports a different Tier-1 identity.
        """
        current_key = StableKey.from_value(self.stable_key)
        paired_key = StableKey.from_value(paired.stable_key)
        if (
            isinstance(current_key, FirstTierStableKey)
            and isinstance(paired_key, FirstTierStableKey)
            and current_key != paired_key
        ):
            raise ValueError("pairing conflicts with the phone's Tier-1 identity")

        connections = self._merge_pairing_connections(
            self._connections, paired.connections
        )
        descriptor = self._merge_pairing_metadata(self._descriptor, paired.descriptor)
        self._connections = connections
        self._retain_or_choose_active_connection()
        self._commit_metadata(descriptor)

    def apply_discovery(
        self: Self, discovered: Phone, *, absorbed: tuple[Phone, ...] = ()
    ) -> bool:
        """Apply a complete discovery aggregate while preserving this instance.

        Inactive observations retain the previous connection timestamp for the
        same endpoint. Connections absent from the new snapshot are removed.

        Args:
            discovered: Fresh physical-phone aggregate from ADB discovery.
            absorbed: Other canonical owners consolidated into this phone.

        Returns:
            ``True`` when effective identity, metadata, or connections changed.
        """
        previous_state = self._discovery_state()
        previous_owners: tuple[Phone, ...] = (self, *absorbed)
        previous = {
            connection.id: connection
            for phone in previous_owners
            for connection in phone.connections
        }
        connections: list[AdbConnection] = []
        for connection in discovered.connections:
            old = previous.get(connection.id)
            if connection.last_connection is None and old is not None:
                connection = replace(connection, last_connection=old.last_connection)
            connections.append(connection)
        self._connections = tuple(sorted(connections, key=lambda item: item.id))
        self._descriptor = discovered.descriptor
        if not discovered.identity.is_provisional:
            self._identity = discovered.identity
        self._retain_or_choose_active_connection()
        self._descriptor = self._with_derived_name(self._descriptor)
        return self._discovery_state() != previous_state

    def _discovery_state(
        self: Self,
    ) -> tuple[PhoneIdentity, PhoneDescriptor, tuple[AdbConnection, ...]]:
        """Return the aggregate state controlled by discovery reconciliation."""
        return self._identity, self._descriptor, self._connections

    def serialize(self: Self, *, json_compatible: bool = False) -> dict[str, object]:
        """Serialize physical metadata and all ADB connections.

        Args:
            json_compatible: Convert connection timestamps to ISO 8601 strings.

        Returns:
            A payload suitable for persistence or application events.
        """
        return {
            "id": self.identity.value,
            "name": self.name,
            "os": self.os,
            "product": self.product,
            "model": self.model,
            "device": self.descriptor.device,
            "stable_key": self.stable_key,
            "hardware_serial": self.hardware_serial,
            "manufacturer": self.manufacturer,
            "android_api_level": self.android_api_level,
            "shell_device_name": self.shell_device_name,
            "preferred_connection_id": self.preferred_connection_id,
            "connections": [
                connection.serialize(json_compatible=json_compatible)
                for connection in self.connections
            ],
        }

    @staticmethod
    def _decode_connections_and_identity(
        payload: dict[str, object],
    ) -> tuple[list[AdbConnection], PhoneIdentity]:
        """Decode current or legacy connection wire shapes into domain values."""
        raw_connections = payload.get("connections")
        if isinstance(raw_connections, list) and raw_connections:
            connection_payloads = raw_connections
            has_nested_connections = True
        else:
            connection_payloads = [payload]
            has_nested_connections = False
        connections = [
            AdbConnection.deserialize(item)
            for item in connection_payloads
            if isinstance(item, dict)
        ]
        if not connections:
            raise ValueError("phone payload contains no valid ADB connections")
        if has_nested_connections:
            return connections, PhoneIdentity(str(payload["id"]))
        identity = (
            PhoneIdentity.from_stable_key(str(payload.get("stable_key") or ""))
            or PhoneIdentity.provisional()
        )
        return connections, identity

    @classmethod
    def deserialize(cls: type[Self], payload: dict[str, object]) -> Phone:
        """Restore a phone aggregate from current or legacy serialized data.

        Args:
            payload: Serialized phone data. Current payloads contain a
                ``connections`` list; legacy payloads describe one endpoint.

        Returns:
            A validated phone aggregate with restored connection preference.

        Raises:
            KeyError: If a required physical identity or connection id is absent.
            TypeError: If connection fields violate their value-object contract.
            ValueError: If the payload has no valid connections or contains
                malformed connection data.
        """
        connections, identity = cls._decode_connections_and_identity(payload)
        text_fields = {
            key: str(payload.get(key) or "")
            for key in (
                "name",
                "os",
                "device",
                "product",
                "model",
                "hardware_serial",
                "manufacturer",
                "stable_key",
                "shell_device_name",
            )
        }
        api_level = payload.get("android_api_level")
        phone = cls(
            connections[0],
            identity=identity,
            name=text_fields["name"],
            os=text_fields["os"],
            device=text_fields["device"] or text_fields["name"],
            product=text_fields["product"],
            model=text_fields["model"],
            hardware_serial=text_fields["hardware_serial"],
            manufacturer=text_fields["manufacturer"],
            android_api_level=(
                cast(int, api_level) if isinstance(api_level, int) else None
            ),
        )
        phone._identity = identity
        phone._connections = tuple(sorted(connections, key=lambda item: item.id))
        phone._descriptor = replace(
            phone._descriptor,
            stable_key=text_fields["stable_key"] or phone.stable_key,
            shell_device_name=text_fields["shell_device_name"],
        )
        preferred = payload.get("preferred_connection_id")
        preferred_id = str(preferred) if preferred is not None else None
        phone._preferred_connection_id = (
            preferred_id
            if preferred_id is not None
            and phone.connection_by_id(preferred_id) is not None
            else phone._choose_target_connection_id()
        )
        phone._descriptor = phone._with_derived_name(phone._descriptor)
        return phone

    def __str__(self: Self) -> str:
        """Return a concise human-readable phone and connection summary."""
        target = self.display_connection
        details = [self.name]
        if self.os:
            android = f"Android {self.os}"
            if self.android_api_level is not None:
                android += f" (API {self.android_api_level})"
            details.append(android)
        connection_type = "Wi-Fi" if target.connectivity_type == "wifi" else "USB"
        details.append(f"{connection_type}: {target.id}")
        if target.state:
            details.append(f"State: {target.state}")
        return " | ".join(details)

    def __repr__(self: Self) -> str:
        """Return a developer-oriented aggregate representation."""
        return (
            f"Phone(identity={self.identity.value!r}, name={self.name!r}, "
            f"connections={self.connections!r})"
        )


def serialize_phone_collection(phones: Iterable[Phone]) -> list[dict[str, object]]:
    """Serialize phones while retaining native datetime values.

    Args:
        phones: Phone aggregates to serialize.

    Returns:
        Serialized payloads in input iteration order.
    """
    return [phone.serialize(json_compatible=False) for phone in phones]
