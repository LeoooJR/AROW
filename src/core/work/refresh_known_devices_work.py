"""
Device list enrichment via ADB shell (getprops and ``ro.serialno``) without extra threads.

Workers only: call from AsyncRunner/off-main jobs that already do blocking ADB I/O.

Public orchestrator :func:`enrich_phones_with_adb_shell_properties` sequences per-property
helpers so breakpoints and stacks stay readable. :class:`RefreshKnownDevicesWork` pairs blocking
listing + enrichment with main-thread emission via :meth:`RefreshKnownDevicesWork.apply_main_thread`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Self, cast

from core.adb.adb_connection import AdbConnection
from core.adb.client import AdbClient
from core.adb.listing import AdbListedConnection
from core.adb.server import AdbServer
from core.devices.phone import Phone, serialize_phone_collection
from core.entrypoint_protocol import CoreSignalEmitter, DeviceReconcileEntrypoint
from core.exceptions import CoreException
from core.signals import CoreSignals, DevicesUpdatedPayload
from core.work.core_runtime_work import CoreRuntimeWork, CoreRuntimeWorkOutcome
from core.work.helper import preflight

# Only states where ``adb -s … shell …`` reliably targets the handset.
_EXECUTABLE_STATES = frozenset(("device",))


def phones_from_adb_listing(observations: list[AdbListedConnection]) -> list[Phone]:
    """Build provisional phone candidates from individual listed endpoints.

    Args:
        observations: Raw ADB rows, including endpoint and display metadata.

    Returns:
        One untracked phone per row for enrichment and reconciliation.
    """
    return [
        Phone(
            observation.connection,
            product=observation.product,
            model=observation.model,
            device=observation.device,
        )
        for observation in observations
    ]


def _phone_is_shell_targetable(phone: Phone) -> bool:
    """True when ``adb -s … shell …`` should target this handset reliably."""
    connection = phone.target_connection
    return connection is not None and connection.state.casefold() in _EXECUTABLE_STATES


def _target_connection(phone: Phone) -> AdbConnection:
    """Fail before running a shell command when discovery has no usable endpoint."""
    connection = phone.target_connection
    if connection is None:
        raise ValueError("phone has no active ADB connection")
    return connection


def enrich_phones_with_manufacturer(adb_client: AdbClient, phones: list[Phone]) -> None:
    """``getprop ro.product.manufacturer`` for each shell-targetable phone."""
    for phone in phones:
        if _phone_is_shell_targetable(phone):
            phone.manufacturer = adb_client.get_product_manufacturer(
                _target_connection(phone)
            )


def enrich_phones_with_product_model(
    adb_client: AdbClient, phones: list[Phone]
) -> None:
    """``getprop ro.product.model`` for each shell-targetable phone."""
    for phone in phones:
        if _phone_is_shell_targetable(phone):
            phone.model = adb_client.get_product_model(_target_connection(phone))


def enrich_phones_with_device_name(adb_client: AdbClient, phones: list[Phone]) -> None:
    """``getprop device_name`` for each shell-targetable phone (non-empty only applies)."""
    for phone in phones:
        if _phone_is_shell_targetable(phone):
            phone.shell_device_name = adb_client.get_device_name_prop(
                _target_connection(phone)
            )


def enrich_phones_with_android_release(
    adb_client: AdbClient, phones: list[Phone]
) -> None:
    """``getprop ro.build.version.release`` for each shell-targetable phone."""
    for phone in phones:
        if _phone_is_shell_targetable(phone):
            phone.os = adb_client.get_android_release(_target_connection(phone))


def enrich_phones_with_android_sdk(adb_client: AdbClient, phones: list[Phone]) -> None:
    """``getprop ro.build.version.sdk`` (API level) for each shell-targetable phone."""
    for phone in phones:
        if _phone_is_shell_targetable(phone):
            phone.android_api_level = adb_client.get_android_sdk_api_level(
                _target_connection(phone)
            )


def enrich_phones_with_ro_serialno(adb_client: AdbClient, phones: list[Phone]) -> None:
    """``getprop ro.serialno`` for each shell-targetable phone (hardware_serial / stable_key)."""
    for phone in phones:
        if _phone_is_shell_targetable(phone):
            phone.hardware_serial = adb_client.get_ro_serialno(
                _target_connection(phone)
            )


def _enrich_phone_with_shell_properties(adb_client: AdbClient, phone: Phone) -> None:
    """Apply the batch ADB shell enrichment payload to one targetable phone."""
    connection = phone.target_connection
    if connection is None:
        return
    props = adb_client.get_shell_enrichment_properties(connection)
    sdk_value = props.get("sdk")
    phone.apply_shell_enrichment(
        manufacturer=str(props.get("manufacturer") or ""),
        model=str(props.get("model") or ""),
        shell_device_name=str(props.get("device_name") or ""),
        os=str(props.get("android_release") or ""),
        android_api_level=sdk_value if isinstance(sdk_value, int) else None,
        hardware_serial=str(props.get("ro_serialno") or ""),
    )


def enrich_phones_with_adb_shell_properties(
    adb_client: AdbClient, phones: list[Phone]
) -> None:
    """
    Full ADB shell property pass: manufacturer/model first (Tier-2 inputs), identity strings,
    then ``ro.serialno`` (Tier-1 wins when present).

    No-op when ``phones`` is empty so refresh/startup avoid redundant work.
    """
    if not phones:
        return
    for phone in phones:
        if _phone_is_shell_targetable(phone):
            _enrich_phone_with_shell_properties(adb_client, phone=phone)


class RefreshKnownDevicesError(CoreException):
    """Refresh known devices work failed."""

    def __init__(self: Self, reason: str) -> None:
        """Initialize a device-refresh failure with its reason."""
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True, slots=True)
class RefreshKnownDevicesOutcome(CoreRuntimeWorkOutcome):
    """Result of :meth:`RefreshKnownDevicesWork.run` (worker thread)."""

    devices: list[Phone] = field(default_factory=list)


class RefreshKnownDevicesWork(CoreRuntimeWork[RefreshKnownDevicesOutcome]):
    """
    Blocking ADB listing + shell property enrichment on a worker; apply emits ``DEVICES_UPDATED``.
    """

    def __init__(
        self: Self,
        adb_server: AdbServer | None,
        adb_client: AdbClient | None,
    ) -> None:
        """Initialize device-refresh work from the active ADB runtime.

        Args:
            adb_server: Active server used to list paired devices.
            adb_client: Active client used for device enrichment.
        """
        self._adb_server = adb_server
        self._adb_client = adb_client

    @preflight(
        check_server_started=True,
        check_client_created=True,
        error_to_raise=lambda self: RefreshKnownDevicesError(
            "ADB server and client must be initialized and healthy before refreshing devices"
        ),
    )
    def run(self: Self) -> RefreshKnownDevicesOutcome:
        """
        List endpoint observations from the bound server, build provisional
        phones, and enrich shell-targetable candidates on the worker thread.

        Device listing uses :meth:`~core.adb.server.AdbServer.list_connections`.
        Enrichment uses :func:`enrich_phones_with_adb_shell_properties`, which
        only targets phones in the ``device`` state. Shell read failures are
        logged and swallowed inside :class:`~core.adb.client.AdbClient`, so
        enrichment degradation does not fail this job.

        Returns:
            RefreshKnownDevicesOutcome: ``devices`` — listed phones, mutated in
            place with best-effort shell metadata for
            :meth:`apply_main_thread` to persist and emit ``DEVICES_UPDATED``.

        Raises:
            AdbClientException: Device listing failed after server-side ADB
            command retries (wraps :class:`~core.adb.exceptions.AdbServerException`
            from subprocess timeout, I/O, or non-success ``adb devices -l``
            result).
            Exception: Any unexpected failure outside the documented ADB listing
            path propagates to AsyncRunner.
        """
        adb_server = cast(AdbServer, self._adb_server)
        adb_client = cast(AdbClient, self._adb_client)
        phones = phones_from_adb_listing(adb_server.list_connections())
        enrich_phones_with_adb_shell_properties(adb_client, phones=phones)
        return RefreshKnownDevicesOutcome(devices=phones)

    @staticmethod
    def apply_main_thread(
        model_entrypoint: CoreSignalEmitter,
        outcome: RefreshKnownDevicesOutcome,
    ) -> None:
        """Reconcile refreshed devices and emit changes on the main thread.

        Args:
            model_entrypoint: Main-thread device-reconciliation boundary.
            outcome: Worker result containing freshly discovered phones.
        """
        reconcile_entrypoint = cast(DeviceReconcileEntrypoint, model_entrypoint)
        adb_server = reconcile_entrypoint.adb_server
        if adb_server is None:
            raise AttributeError(
                "ADB server must be initialized before applying refresh outcome"
            )
        reconcile_result = reconcile_entrypoint.reconcile_paired_devices(
            outcome.devices
        )
        if not reconcile_result.has_changes:
            return
        phone_id_rebindings = {
            change.previous_phone_id: change.current_phone_id
            for change in reconcile_result.identity_changes
        }
        phone_id_rebindings.update(
            {
                merge.absorbed_phone_id: merge.canonical_phone_id
                for merge in reconcile_result.merges
            }
        )
        reconcile_entrypoint.emit_core_signal(
            CoreSignals.DEVICES_UPDATED,
            DevicesUpdatedPayload(
                devices=serialize_phone_collection(adb_server.paired_devices),
                phone_id_rebindings=phone_id_rebindings,
            ),
        )

    @staticmethod
    def apply_failure_main_thread(
        model_entrypoint: CoreSignalEmitter, error: BaseException
    ) -> None:
        """Emit a generic core error for a device-refresh failure."""
        RefreshKnownDevicesWork.emit_generic_error(
            model_entrypoint,
            source="RefreshKnownDevicesWork",
            message=str(error),
            error=error,
        )
