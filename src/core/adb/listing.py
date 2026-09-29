"""Typed rows reported by ``adb devices -l``."""

from __future__ import annotations

from dataclasses import dataclass

from core.adb.adb_connection import AdbConnection


@dataclass(frozen=True, slots=True)
class AdbListedConnection:
    """One listed ADB endpoint and its best-effort handset metadata.

    Attributes:
        connection: Immutable endpoint state from the ADB listing.
        product: Android product identifier from the row.
        model: Model token from the row.
        device: Android device codename from the row.
    """

    __hash__ = None  # type: ignore[assignment]

    connection: AdbConnection
    product: str
    model: str
    device: str
