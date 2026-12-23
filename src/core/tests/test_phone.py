"""Tests for physical phones, ADB connections, identities, and repositories."""

from __future__ import annotations

import datetime
from dataclasses import FrozenInstanceError
from typing import Self

import pytest

from core.adb.adb_connection import AdbConnection
from core.devices.phone import Phone, PhoneDescriptor, PhoneIdentity
from core.devices.phone_repository import PhoneRepository

pytestmark = [pytest.mark.devices]


def _connection(
    id: str,
    *,
    state: str = "device",
    kind: str = "usb",
    at: datetime.datetime | None = None,
) -> AdbConnection:
    return AdbConnection.observed(
        id,
        state=state,
        connectivity_type=kind,  # type: ignore[arg-type]
        observed_at=at,
    )


class TestAdbConnection:
    def test_active_observation_records_timestamp(self: Self) -> None:
        at = datetime.datetime(2025, 6, 15, 10, 30)
        active = _connection("usb-1", at=at)
        offline = _connection("wifi-1", state="offline", at=at)

        assert active.is_active is True
        assert active.last_connection == at
        assert offline.is_active is False
        assert offline.last_connection is None

    def test_connection_is_immutable_structural_and_unhashable(self: Self) -> None:
        first = _connection("usb-1")
        second = AdbConnection.deserialize(first.serialize())

        assert first == second
        with pytest.raises(FrozenInstanceError):
            first.state = "offline"  # type: ignore[misc]
        with pytest.raises(TypeError):
            hash(first)

    def test_connection_json_timestamp_round_trip(self: Self) -> None:
        at = datetime.datetime(2025, 6, 15, 10, 30)
        payload = _connection("usb-1", at=at).serialize(json_compatible=True)

        assert payload["last_connection"] == "2025-06-15T10:30:00"
        assert AdbConnection.deserialize(payload).last_connection == at


class TestPhoneIdentity:
    def test_tier_one_identity_is_hashable(self: Self) -> None:
        first = PhoneIdentity.from_stable_key("hw:v1:SERIAL-1")
        second = PhoneIdentity.from_stable_key("hw:v1:SERIAL-1")

        assert first is not None and first == second
        assert hash(first) == hash(second)

    def test_tier_two_identity_is_rejected(self: Self) -> None:
        assert PhoneIdentity.from_stable_key(f"fp:v1:{'a' * 64}") is None
        assert PhoneIdentity.provisional().is_provisional is True


class TestPhone:
    @pytest.mark.parametrize(
        ("manufacturer", "model", "product", "device", "expected"),
        [
            ("Google", "Pixel", "", "", "Google Pixel"),
            ("", "Pixel", "", "", "Pixel"),
            ("", "", "pixel-product", "", "pixel-product"),
            ("", "", "", "pixel-code", "pixel-code"),
            ("", "", "", "", "usb-1"),
        ],
    )
    def test_display_name_follows_metadata_precedence(
        self: Self,
        manufacturer: str,
        model: str,
        product: str,
        device: str,
        expected: str,
    ) -> None:
        phone = Phone(
            _connection("usb-1"),
            manufacturer=manufacturer,
            model=model,
            product=product,
            device=device,
        )

        assert phone.name == expected

    def test_display_name_uses_short_tail_for_opaque_endpoint(self: Self) -> None:
        phone = Phone(_connection("opaque.network.identifier-12345678"))

        assert phone.name == "Android device (12345678)"
        phone.shell_device_name = " Field handset "
        assert phone.name == "Field handset"

    def test_shell_name_precedes_manufacturer_and_model(self: Self) -> None:
        phone = Phone(_connection("usb-1"), manufacturer="Google", model="Pixel")

        phone.shell_device_name = " Field handset "

        assert phone.name == "Field handset"

    def test_constructor_prefers_tier_one_identity_without_fingerprint(
        self: Self,
    ) -> None:
        supplied = PhoneIdentity("saved-identity")
        provisional = Phone(
            _connection("usb-1"),
            identity=supplied,
            manufacturer="Google",
            model="Pixel",
            hardware_serial=" unknown ",
        )
        identified = Phone(
            _connection("usb-2"), identity=supplied, hardware_serial="SERIAL-1"
        )

        assert provisional.identity is supplied
        assert provisional.hardware_serial == ""
        assert provisional.stable_key == ""
        assert identified.identity == PhoneIdentity("hw:v1:SERIAL-1")

    def test_blank_shell_enrichment_clears_name_but_preserves_known_serial(
        self: Self,
    ) -> None:
        phone = Phone(_connection("usb-1"), hardware_serial="SERIAL-1", model="Pixel")
        phone.shell_device_name = "Field handset"

        phone.apply_shell_enrichment(
            manufacturer="",
            model="",
            shell_device_name="",
            os="",
            android_api_level=None,
            hardware_serial=" unknown ",
        )

        assert phone.hardware_serial == "SERIAL-1"
        assert phone.identity == PhoneIdentity("hw:v1:SERIAL-1")
        assert phone.shell_device_name == ""
        assert phone.name == "Pixel"

    def test_pairing_preserves_known_metadata_and_newest_connection_time(
        self: Self,
    ) -> None:
        early = datetime.datetime(2025, 6, 15, 10, 30)
        late = datetime.datetime(2025, 6, 15, 10, 40)
        phone = Phone(_connection("usb-1", at=late), model="Pixel")
        phone.add_connection(_connection("wifi-1", kind="wifi", at=early))
        phone.select_connection("wifi-1")
        paired = Phone(_connection("usb-1", at=early))
        paired.add_connection(_connection("wifi-1", state="offline", kind="wifi"))

        phone.apply_pairing(paired)

        assert phone.model == "Pixel"
        assert phone.connection_by_id("usb-1").last_connection == late  # type: ignore[union-attr]
        assert phone.connection_by_id("wifi-1").last_connection == early  # type: ignore[union-attr]
        assert phone.target_connection is not None
        assert phone.target_connection.id == "usb-1"

    def test_pairing_prefers_nonblank_new_metadata(self: Self) -> None:
        phone = Phone(
            _connection("usb-1"),
            hardware_serial="SERIAL-1",
            manufacturer="Old",
            model="Old model",
        )
        paired = Phone(
            _connection("wifi-1", kind="wifi"),
            hardware_serial="SERIAL-1",
            manufacturer="Google",
            model="Pixel",
            os="15",
            android_api_level=35,
        )
        paired.shell_device_name = "Field phone"

        phone.apply_pairing(paired)

        assert phone.identity == PhoneIdentity("hw:v1:SERIAL-1")
        assert phone.manufacturer == "Google"
        assert phone.model == "Pixel"
        assert phone.os == "15"
        assert phone.android_api_level == 35
        assert phone.name == "Field phone"

    def test_pairing_rejects_conflicting_tier_one_without_mutation(self: Self) -> None:
        phone = Phone(_connection("usb-1"), hardware_serial="SERIAL-1")
        paired = Phone(_connection("wifi-1", kind="wifi"), hardware_serial="SERIAL-2")
        original_descriptor = phone.descriptor
        original_connections = phone.connections

        with pytest.raises(ValueError, match="Tier-1 identity"):
            phone.apply_pairing(paired)

        assert phone.descriptor is original_descriptor
        assert phone.connections == original_connections

    def test_deserialize_preserves_saved_identity_key_and_preference(
        self: Self,
    ) -> None:
        phone = Phone(_connection("usb-1"))
        phone.add_connection(_connection("wifi-1", state="offline", kind="wifi"))
        payload = phone.serialize(json_compatible=True)
        payload["stable_key"] = "hw:v1:PERSISTED"
        payload["preferred_connection_id"] = "wifi-1"

        restored = Phone.deserialize(payload)

        assert restored.identity == phone.identity
        assert restored.stable_key == "hw:v1:PERSISTED"
        assert restored.preferred_connection_id == "wifi-1"
        assert restored.target_connection is not None
        assert restored.target_connection.id == "usb-1"

    def test_deserialize_rejects_non_dict_connection_entries(self: Self) -> None:
        payload: dict[str, object] = {"id": "phone-1", "connections": [42, "bad"]}

        with pytest.raises(ValueError, match="no valid ADB connections"):
            Phone.deserialize(payload)

    def test_empty_connection_list_uses_legacy_flat_endpoint(self: Self) -> None:
        restored = Phone.deserialize({"id": "usb-1", "connections": []})

        assert restored.identity.is_provisional
        assert [connection.id for connection in restored.connections] == ["usb-1"]

    def test_legacy_payload_uses_tier_one_stable_identity(self: Self) -> None:
        restored = Phone.deserialize({"id": "usb-1", "stable_key": "hw:v1:SERIAL-1"})

        assert restored.identity == PhoneIdentity("hw:v1:SERIAL-1")
        assert restored.stable_key == "hw:v1:SERIAL-1"

    def test_phone_owns_connections_without_endpoint_forwarding(self: Self) -> None:
        phone = Phone(_connection("usb-1"), model="Pixel")

        assert phone.connections[0].id == "usb-1"
        assert phone.target_connection is phone.connections[0]
        assert not hasattr(phone, "state")
        assert not hasattr(phone, "ip")
        assert not hasattr(phone, "last_connection")

    def test_phone_prefers_sticky_connection_then_usb_fallback(self: Self) -> None:
        phone = Phone(_connection("usb-1"))
        phone.add_connection(_connection("wifi-1", kind="wifi"))
        phone.select_connection("wifi-1")

        assert phone.target_connection is not None
        assert phone.target_connection.id == "wifi-1"

        discovered = Phone(_connection("usb-1"), identity=phone.identity)
        discovered.add_connection(_connection("wifi-1", state="offline", kind="wifi"))
        phone.apply_discovery(discovered)

        assert phone.target_connection is not None
        assert phone.target_connection.id == "usb-1"

    def test_phone_has_no_target_when_every_connection_is_inactive(self: Self) -> None:
        phone = Phone(_connection("usb-1", state="offline"))

        assert phone.target_connection is None
        with pytest.raises(ValueError, match="not active"):
            phone.select_connection("usb-1")

    def test_tier_one_enrichment_promotes_provisional_identity(self: Self) -> None:
        phone = Phone(_connection("usb-1"))
        assert phone.identity.is_provisional

        phone.apply_shell_enrichment(
            manufacturer="Google",
            model="Pixel",
            shell_device_name="Field phone",
            os="15",
            android_api_level=35,
            hardware_serial="SERIAL-1",
        )

        assert phone.identity == PhoneIdentity("hw:v1:SERIAL-1")
        assert phone.stable_key == "hw:v1:SERIAL-1"
        assert phone.name == "Field phone"

    def test_apply_discovery_preserves_inactive_connection_recency(self: Self) -> None:
        at = datetime.datetime(2025, 6, 15, 10, 30)
        phone = Phone(_connection("usb-1", at=at))
        discovered = Phone(
            _connection("usb-1", state="offline"), identity=phone.identity
        )

        changed = phone.apply_discovery(discovered)

        assert changed is True
        assert phone.connections[0].state == "offline"
        assert phone.connections[0].last_connection == at

    def test_apply_discovery_reports_effective_noop(self: Self) -> None:
        at = datetime.datetime(2025, 6, 15, 10, 30)
        phone = Phone(_connection("usb-1", at=at), model="Pixel")
        discovered = Phone(
            _connection("usb-1", at=at),
            identity=phone.identity,
            model="Pixel",
        )

        changed = phone.apply_discovery(discovered)

        assert changed is False

    def test_nested_serialization_round_trip(self: Self) -> None:
        phone = Phone(
            _connection("usb-1"),
            hardware_serial="SERIAL-1",
            model="Pixel",
        )
        phone.add_connection(_connection("wifi-1", kind="wifi"))

        payload = phone.serialize(json_compatible=True)
        restored = Phone.deserialize(payload)

        assert payload["id"] == "hw:v1:SERIAL-1"
        assert len(payload["connections"]) == 2  # type: ignore[arg-type]
        assert restored.identity == phone.identity
        assert restored.connections == phone.connections

    def test_legacy_flat_payload_becomes_one_connection(self: Self) -> None:
        restored = Phone.deserialize(
            {
                "id": "legacy-endpoint",
                "name": "Pixel",
                "state": "offline",
                "connectivity_type": "usb",
                "last_connection": "2025-06-15T10:30:00",
            }
        )

        assert restored.identity.is_provisional
        assert restored.connections[0].id == "legacy-endpoint"
        assert restored.connections[0].last_connection == datetime.datetime(
            2025, 6, 15, 10, 30
        )

    def test_phone_and_descriptor_are_unhashable(self: Self) -> None:
        phone = Phone(_connection("usb-1"))
        descriptor = PhoneDescriptor(name="Pixel")

        assert phone == phone
        assert phone != Phone(_connection("usb-1"))
        with pytest.raises(TypeError):
            hash(phone)
        with pytest.raises(TypeError):
            hash(descriptor)


class TestPhoneRepository:
    def test_indexes_physical_identity_and_connections(self: Self) -> None:
        phone = Phone(_connection("usb-1"), hardware_serial="SERIAL-1")
        phone.add_connection(_connection("wifi-1", kind="wifi"))
        repository = PhoneRepository()

        repository.add(phone)

        assert repository.get("hw:v1:SERIAL-1") is phone
        assert repository.get_by_connection_id("usb-1") is phone
        assert repository.get_by_connection_id("wifi-1") is phone

    def test_reindex_preserves_working_instance(self: Self) -> None:
        phone = Phone(_connection("usb-1"))
        repository = PhoneRepository()
        repository.add(phone)
        old_identity = phone.identity.value

        phone.hardware_serial = "SERIAL-1"
        repository.reindex(
            phone,
            old_identity=old_identity,
            old_connection_ids=("usb-1",),
        )

        assert repository.get(old_identity) is None
        assert repository.get("hw:v1:SERIAL-1") is phone
        assert repository.working_device is phone

    def test_selection_and_removal_require_exact_instance(self: Self) -> None:
        identity = PhoneIdentity("hw:v1:SERIAL-1")
        stored = Phone(_connection("usb-1"), identity=identity)
        clone = Phone(_connection("usb-2"), identity=identity)
        repository = PhoneRepository()
        repository.add(stored)

        with pytest.raises(ValueError):
            repository.working_device = clone
        repository.remove(clone)

        assert repository.get(identity.value) is stored
        repository.remove(stored)
        assert repository.get(identity.value) is None
