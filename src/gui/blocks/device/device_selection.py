"""Device-selection blocks."""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass, field
from typing import Final, Self

from PySide6.QtCore import (
    QElapsedTimer,
    QEvent,
    QItemSelectionModel,
    QObject,
    Qt,
    QTimer,
    Slot,
)
from PySide6.QtWidgets import QFrame, QSizePolicy, QVBoxLayout, QWidget

from gui import faker as ui_faker
from gui.animation import apply_highlight_level, compute_sine_pulse_level
from gui.blocks.base import Block
from gui.blocks.device.device_empty_state import DeviceEmptyState
from gui.blocks.device.device_item import DeviceItem
from gui.blocks.device.device_settings import device_settings
from gui.components import GroupBox, HelperText, List, ToolButton
from gui.constants.colors import Theme
from gui.constants.icons import GenericIcons
from gui.constants.settings import Settings
from gui.signals import signals
from gui.wrapper import GridLayoutWrapper, HorizontalLayoutWrapper
from logger import logger


def _latest_phone_connection(payload: dict) -> dt.datetime | None:
    """Return the most recent timestamp across a phone's current connections."""
    connections = payload.get("connections")
    if not isinstance(connections, list):
        return None
    timestamps: list[dt.datetime] = []
    for connection in connections:
        if isinstance(connection, dict):
            timestamp = connection.get("last_connection")
            if isinstance(timestamp, dt.datetime):
                timestamps.append(timestamp)
    return max(timestamps) if timestamps else None


class DeviceSelectionBlock(QFrame, Block):
    """Available-device list block used by the device selection panel."""

    @dataclass(frozen=True)
    class Text:
        add_device_tooltip: Final[str] = "Add a device"
        refresh_button_tooltip: Final[str] = "Refresh device list"
        select_helper_text: Final[str] = "Select a device to work with"
        available_devices_group_title: Final[str] = "Available devices"
        placeholder_primary_device: Final[str] = field(
            default_factory=ui_faker.generate_android_device_model
        )
        placeholder_secondary_device: Final[str] = field(
            default_factory=ui_faker.generate_android_device_model
        )
        placeholder_unknown_device: Final[str] = "Unknown Device"
        placeholder_operating_system: Final[str] = field(
            default_factory=ui_faker.generate_android_release_label
        )
        placeholder_location_primary: Final[str] = field(
            default_factory=ui_faker.generate_city_state_location
        )
        placeholder_location_secondary: Final[str] = field(
            default_factory=ui_faker.generate_city_state_location
        )
        placeholder_last_connection_active: Final[str] = "Active now"
        placeholder_last_connection_recent: Final[str] = "30 min ago"
        placeholder_last_connection_old: Final[str] = "2 hours ago"
        placeholder_primary_device_id: Final[str] = field(
            default_factory=lambda: str(uuid.uuid4())
        )
        placeholder_secondary_device_id: Final[str] = field(
            default_factory=lambda: str(uuid.uuid4())
        )
        placeholder_unknown_device_id: Final[str] = field(
            default_factory=lambda: str(uuid.uuid4())
        )

    @dataclass
    class UI:
        available_device_list: List
        available_device_empty_state: DeviceEmptyState
        available_device_wrapper: HorizontalLayoutWrapper
        available_device_group_box: GroupBox
        add_device_button: ToolButton
        refresh_button: ToolButton
        buttons_wrapper: GridLayoutWrapper
        select_helper_text: HelperText

    def __init__(self: Self, parent: QWidget | None = None) -> None:
        """Build the available-device list block and its action controls."""
        super().__init__(parent)

        self._device_item_type = DeviceItem
        self.texts = DeviceSelectionBlock.Text()

        layout = QVBoxLayout()
        layout.setContentsMargins(*Settings.SPACING.MARGIN_NONE)
        layout.setSpacing(Settings.SPACING.XS)

        available_device_list = List(None)
        available_device_list.setObjectName("available-device-list")
        available_device_empty_state = DeviceEmptyState(
            available_device_list.viewport()
        )
        available_device_empty_state.setObjectName("available-device-empty-state")
        available_device_empty_state.hide()

        add_device_button = ToolButton(
            self,
            icon=GenericIcons.PLUS,
            tooltip=self.texts.add_device_tooltip,
        )
        add_device_button.setEnabled(True)
        add_device_button.setObjectName("add-device-button")

        refresh_button = ToolButton(
            self,
            icon=GenericIcons.ARROW_CLOCKWISE,
            tooltip=self.texts.refresh_button_tooltip,
        )
        refresh_button.setEnabled(True)
        refresh_button.setObjectName("refresh-button")

        buttons_wrapper = GridLayoutWrapper(
            self,
            widgets=[
                (add_device_button, 0, 0),
                (refresh_button, 0, 1),
            ],
            spacing=Settings.SPACING.SM,
        )
        buttons_wrapper.setObjectName("available-device-actions")

        available_device_wrapper = HorizontalLayoutWrapper(
            self,
            widgets=[available_device_list, buttons_wrapper],
            spacing=Settings.SPACING.MD,
        )
        available_device_wrapper.get_layout().setStretchFactor(available_device_list, 1)
        available_device_wrapper.get_layout().setStretchFactor(buttons_wrapper, 0)

        select_helper_text = HelperText(self, self.texts.select_helper_text)

        available_device_group_box = GroupBox(
            self,
            layout=QVBoxLayout(),
            widgets=[available_device_wrapper, select_helper_text],
            title=self.texts.available_devices_group_title,
        )
        available_device_group_box.setObjectName("available-device-group-box")
        layout.addWidget(available_device_group_box)
        layout.setStretchFactor(available_device_group_box, 1)
        self.setLayout(layout)

        self.ui = DeviceSelectionBlock.UI(
            available_device_list=available_device_list,
            available_device_empty_state=available_device_empty_state,
            available_device_group_box=available_device_group_box,
            available_device_wrapper=available_device_wrapper,
            add_device_button=add_device_button,
            refresh_button=refresh_button,
            buttons_wrapper=buttons_wrapper,
            select_helper_text=select_helper_text,
        )

        available_device_list.viewport().installEventFilter(self)

        self._highlight_pulse_timer = QTimer(self)
        self._highlight_pulse_timer.setSingleShot(False)
        self._highlight_pulse_timer.timeout.connect(self._on_highlight_pulse_tick)
        self._highlight_stop_timer = QTimer(self)
        self._highlight_stop_timer.setSingleShot(True)
        self._highlight_stop_timer.timeout.connect(self._stop_highlight_attention)
        self._highlight_elapsed = QElapsedTimer()

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(False)
        self._refresh_timer.timeout.connect(self._on_refresh_timer_tick)
        self._refresh_timer.setInterval(device_settings.REFRESH_MS)
        self._refresh_timer.start()

        self.ui.available_device_list.selectionModel().clear()  # Clear the selection model to avoid any residual selection when the list is empty.
        self._active_device_id: str | None = None
        self._is_extended = False

        self._finalize_ui_hooks()
        self._update_available_device_empty_state_visibility()

    def eventFilter(self: Self, watched: QObject, event: QEvent) -> bool:
        """Keep placeholder geometry and row hints synced with list viewport events."""
        if watched is self.ui.available_device_list.viewport() and event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.Show,
        ):
            self._reposition_available_device_empty_state()
            self._sync_available_device_item_size_hints()
        return super().eventFilter(watched, event)

    def _set_alignment(self: Self) -> None:
        """Align helper text and action buttons inside the device group box."""
        self.ui.available_device_group_box.layout().setAlignment(
            self.ui.select_helper_text, Qt.AlignmentFlag.AlignLeft
        )
        self.ui.available_device_wrapper.get_layout().setAlignment(
            self.ui.buttons_wrapper,
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight,
        )

    def _set_size_policy(self: Self) -> None:
        """Set resize behavior for the list, wrapper, group box, and helper text."""
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.ui.available_device_list.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self.ui.available_device_wrapper.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self.ui.available_device_group_box.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self.ui.select_helper_text.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )

    def _connect_signals(self: Self) -> None:
        """Wire device list actions, selection events, and model-change refresh hooks."""

        #### Signals for handling the device list actions ####
        self.ui.add_device_button.clicked.connect(
            signals.DEVICE.AddDeviceRequested.emit
        )
        self.ui.refresh_button.clicked.connect(self._on_refresh_button_clicked)
        self.ui.available_device_list.itemClicked.connect(self._on_device_selected)
        self.ui.available_device_list.itemSelectionChanged.connect(
            self._sync_available_device_selection_state
        )
        signals.DEVICE.RemoveDeviceRequested.connect(self._on_remove_device_requested)

        #### Signals for handling the device selection panel visibility requests ####
        signals.UI.ExtendDeviceSelectionPanelRequested.connect(self.extend)
        signals.UI.ShortenDeviceSelectionPanelRequested.connect(self.shorten)

        #### Signals for handling the authentification / selection workflow ####
        signals.DEVICE.AuthentificationSucceeded.connect(
            self._on_authentification_succeeded
        )
        signals.DEVICE.DeviceSelectionSucceeded.connect(
            self._on_device_selection_succeeded
        )
        signals.DEVICE.DeviceSelectionFailed.connect(self._on_device_selection_failed)
        signals.DEVICE.DevicesUpdated.connect(self._on_devices_updated)

        signals.UI.DisplayLeftPanelsRequested.connect(
            self._on_left_panels_display_requested
        )

        #### Signals for handling the device list model changes ####
        model = self.ui.available_device_list.model()
        model.rowsInserted.connect(self._on_available_device_list_model_changed)
        model.rowsRemoved.connect(self._on_available_device_list_model_changed)
        model.modelReset.connect(self._on_available_device_list_model_changed)
        model.layoutChanged.connect(self._on_available_device_list_model_changed)
        model.dataChanged.connect(self._on_available_device_list_model_changed)

        #### Signals for handling the helper animation requests ####
        signals.UI.RunHelperAnimationRequested.connect(self._on_run_helper_animation)
        signals.UI.MapTabActivated.connect(self._on_map_tab_activated)

    ### Slots ###

    @Slot()
    def _on_refresh_timer_tick(self: Self, *, now: dt.datetime | None = None) -> None:
        """Refresh live last-connection labels on every device row."""
        ref = now if now is not None else dt.datetime.now()
        for list_item in self.ui.available_device_list.iter_items():
            if isinstance(list_item, self._device_item_type):
                list_item.refresh_last_connection_label(now=ref)
                list_item.refresh_badge(now=ref)

    def _reposition_available_device_empty_state(self: Self) -> None:
        """Resize and center the empty-state placeholder over the list viewport."""
        viewport = self.ui.available_device_list.viewport()
        placeholder = self.ui.available_device_empty_state
        inset = Settings.SPACING.XS
        available_geometry = viewport.rect().adjusted(inset, inset, -inset, -inset)
        card_width = min(
            device_settings.EMPTY_STATE_WIDTH,
            available_geometry.width(),
        )
        card_x = available_geometry.x() + (
            (available_geometry.width() - card_width) // 2
        )
        placeholder.fit_to_available_width(card_width)
        placeholder.setGeometry(
            card_x,
            available_geometry.y(),
            card_width,
            available_geometry.height(),
        )
        placeholder.raise_()

    def _update_available_device_empty_state_visibility(self: Self) -> None:
        """Show the empty-state placeholder only when the device list is empty."""
        is_empty = self.ui.available_device_list.count() == 0
        self.ui.available_device_empty_state.setVisible(is_empty)
        self.ui.select_helper_text.setVisible(not is_empty)
        self.ui.buttons_wrapper.setVisible(not is_empty)
        if is_empty:
            self._reposition_available_device_empty_state()

    @Slot()
    def _on_available_device_list_model_changed(self: Self) -> None:
        """Refresh placeholder, selection styling, and row sizes after list changes."""
        self._update_available_device_empty_state_visibility()
        self._sync_available_device_item_presentation_state()
        self._sync_available_device_selection_state()
        self._sync_available_device_item_size_hints()

    def _sync_available_device_item_presentation_state(self: Self) -> None:
        """Apply the block's current compact/extended mode to every device row."""
        for item in self.ui.available_device_list.iter_items():
            if isinstance(item, self._device_item_type):
                if self._is_extended:
                    item.extend()
                else:
                    item.shorten()

    @Slot()
    def _sync_available_device_selection_state(self: Self) -> None:
        """Mirror QListWidget selection state onto each custom device row widget."""
        for item in self.ui.available_device_list.iter_items():
            if isinstance(item, self._device_item_type):
                item.set_selected(selected=item.isSelected())

    def _sync_available_device_item_size_hints(self: Self) -> None:
        """Recalculate custom row size hints after width or content changes."""
        for item in self.ui.available_device_list.iter_items():
            if isinstance(item, self._device_item_type):
                item._sync_size_hint()

    def _find_available_device_item(self: Self, device_id: str) -> DeviceItem | None:
        """Return the list row matching ``device_id`` when present."""
        for item in self.ui.available_device_list.iter_items():
            if isinstance(item, self._device_item_type) and item.id == device_id:
                return item
        return None

    @Slot()
    def _on_left_panels_display_requested(self: Self) -> None:
        """Resync device row presentation when the left panels are shown again."""
        self._sync_available_device_item_presentation_state()

    @Slot(dict)
    def _on_authentification_succeeded(self: Self, device: dict) -> None:
        """Insert or refresh the canonical row after successful pairing."""
        last_connection = _latest_phone_connection(device)
        item = self._find_available_device_item(device["id"])
        if item is None:
            self._device_item_type.add_to_list(
                self.ui.available_device_list,
                id=device["id"],
                text=device["name"],
                type="available",
                badge="new",
                operating_system=device["os"],
                location="N/A",
                last_connection=last_connection,
                alert_highlight=True,
            )
        else:
            item.name = device["name"]
            item.operating_system = device["os"]
            item.last_connection = last_connection
        self.ui.available_device_list.sortItems()
        self._on_available_device_list_model_changed()

    @Slot(object)
    def _on_device_selected(self: Self, item: object) -> None:
        """Request selection of the clicked device item."""
        if item is None:
            return
        if isinstance(item, self._device_item_type):
            if item.id == self._active_device_id:
                return
            signals.DEVICE.DeviceSelectionRequested.emit(item.id, item.name)
        else:
            logger.warning(
                "Selected device list item has an unexpected type",
                item_type=type(item).__name__,
            )

    @Slot(str, str, str)
    def _on_device_selection_succeeded(
        self: Self, simulation_id: str, device_id: str, device_name: str
    ) -> None:
        """Mark the currently selected row active after selection succeeds."""
        selected_item = self._find_available_device_item(device_id)
        if selected_item is None:
            logger.warning(
                "Selected device row could not be found",
                device_id=device_id,
                device_name=device_name,
            )
            return
        self._active_device_id = device_id
        # Ensure that no other device is active.
        for list_item in self.ui.available_device_list.iter_items():
            if (
                isinstance(list_item, self._device_item_type)
                and list_item.id != device_id
                and list_item.badge == "active"
            ):
                list_item.badge = "trusted"
        # Mark the selected device as active.
        selected_item.badge = "active"
        self.ui.available_device_list.setCurrentItem(selected_item)
        # Refresh the device list.
        self._on_available_device_list_model_changed()

    @Slot(str, str)
    def _on_device_selection_failed(
        self: Self, device_id: str, device_name: str
    ) -> None:
        """Clear the current row selection after selection failure."""
        self._active_device_id = None
        self.ui.available_device_list.setCurrentItem(
            None, QItemSelectionModel.SelectionFlag.Clear
        )
        self.ui.available_device_list.sortItems()
        self._on_available_device_list_model_changed()

    @Slot(object, object)
    def _on_devices_updated(
        self: Self,
        devices: list[dict],
        phone_id_rebindings: dict[str, str] | None = None,
    ) -> None:
        """Replace the available-device list from controller-provided device data."""
        previous_active_device_id = self._active_device_id
        if previous_active_device_id is not None:
            previous_active_device_id = (phone_id_rebindings or {}).get(
                previous_active_device_id,
                previous_active_device_id,
            )
        self.ui.available_device_list.clear()
        for device in devices:
            last_connection = _latest_phone_connection(device)
            self._device_item_type.add_to_list(
                self.ui.available_device_list,
                id=device["id"],
                text=device["name"],
                type="available",
                device_kind="mobile",
                badge="new",
                operating_system=device["os"],
                location="N/A",
                last_connection=last_connection,
            )
        self.ui.available_device_list.sortItems()
        if previous_active_device_id is None:
            self._active_device_id = None
            self.ui.available_device_list.setCurrentItem(
                None, QItemSelectionModel.SelectionFlag.Clear
            )
        else:
            active_item = self._find_available_device_item(previous_active_device_id)
            if active_item is None:
                self._active_device_id = None
                self.ui.available_device_list.setCurrentItem(
                    None, QItemSelectionModel.SelectionFlag.Clear
                )
            else:
                self._active_device_id = previous_active_device_id
                active_item.badge = "active"
                self.ui.available_device_list.setCurrentItem(active_item)
        self._on_available_device_list_model_changed()

    @Slot()
    def _on_refresh_button_clicked(self: Self) -> None:
        """Emit a device-list refresh request from the refresh action button."""
        logger.info("Device list refresh requested")
        signals.DEVICE.RefreshDeviceListRequested.emit()

    @Slot(str)
    def _on_remove_device_requested(self: Self, id: str) -> None:
        """Remove the matching device row when a row-level delete action is requested.
        id: The id of the device to remove.
        """
        logger.info("Device removal requested", device_id=id)
        self._remove_device_row(id)
        self.ui.available_device_list.sortItems()
        self._on_available_device_list_model_changed()

    def _remove_device_row(self: Self, device_id: str) -> None:
        """Clear any selection or active-device reference to a removed row."""
        current_item_before_removal = self.ui.available_device_list.currentItem()
        for item_index, item in enumerate(
            self.ui.available_device_list.iter_items(), start=0
        ):
            if isinstance(item, self._device_item_type) and item.id == device_id:
                removed_item: DeviceItem = self.ui.available_device_list.takeItem(
                    item_index
                )
                if removed_item is not None:
                    if (
                        removed_item == current_item_before_removal
                    ):  # The removed item was the current item
                        self.ui.available_device_list.setCurrentItem(
                            None, QItemSelectionModel.SelectionFlag.Clear
                        )
                    if removed_item.id == self._active_device_id:
                        self._active_device_id = None
                    del removed_item
                    return

    def apply_theme_icons(self: Self, theme: Theme) -> None:
        """Refresh empty-state, action-button, and row icons for the active theme."""
        self.ui.available_device_empty_state.apply_theme_icons(theme)
        self.ui.add_device_button.apply_theme_icons(theme)
        self.ui.refresh_button.apply_theme_icons(theme)
        for lw_item in self.ui.available_device_list.iter_items():
            if isinstance(lw_item, self._device_item_type):
                lw_item.apply_theme_icons(theme)

    @Slot()
    def _on_highlight_pulse_tick(self: Self) -> None:
        """Advance the transient attention pulse on the available-device list."""
        cycle_ms = device_settings.ATTENTION_HIGHLIGHT_PULSE_CYCLE_MS
        elapsed = self._highlight_elapsed.elapsed()
        level = compute_sine_pulse_level(elapsed, cycle_ms=cycle_ms)
        apply_highlight_level(
            self.ui.available_device_list,
            property_name="device-list-highlight-level",
            level=level,
        )

    def _is_block_visible_to_user(self: Self) -> bool:
        """Return whether the left sidebar ancestor chain is visible to the user."""
        sidebar = None
        for candidate in self.window().findChildren(QWidget, "left-panels-wrapper"):
            if candidate.isAncestorOf(self) and (
                sidebar is None or sidebar.isAncestorOf(candidate)
            ):
                sidebar = candidate
        return sidebar.isVisible() if sidebar is not None else self.isVisible()

    def _should_run_device_attention_highlight(self: Self) -> bool:
        """True when the list is shown and no device row is selected yet."""
        if not self._is_block_visible_to_user():
            return False
        if not self.ui.available_device_list.isVisible():
            return False
        if self.ui.available_device_list.currentItem() is not None:
            return False
        if self._active_device_id is not None:
            return False
        return True

    @Slot()
    def _on_run_helper_animation(self: Self) -> None:
        """Start attention pulse when idle helper is requested and guards pass."""
        if not self._should_run_device_attention_highlight():
            return
        self._start_highlight_attention()

    @Slot()
    def _on_map_tab_activated(self: Self) -> None:
        """Start attention pulse when the Map tab is activated and guards pass."""
        if not self._should_run_device_attention_highlight():
            return
        self._start_highlight_attention()

    def _start_highlight_attention(self: Self) -> None:
        """Start the attention pulse and set the list highlight level."""
        self._stop_highlight_attention()
        self._highlight_elapsed.start()
        self._highlight_pulse_timer.start(device_settings.ATTENTION_HIGHLIGHT_UPDATE_MS)
        self._highlight_stop_timer.start(device_settings.ATTENTION_HIGHLIGHT_DURATION)

    @Slot()
    def _stop_highlight_attention(self: Self) -> None:
        """Stop the attention pulse and reset the list highlight level."""
        self._highlight_pulse_timer.stop()
        self._highlight_stop_timer.stop()
        apply_highlight_level(
            self.ui.available_device_list,
            property_name="device-list-highlight-level",
            level=0,
        )

    def add_list_items_placeholder(self: Self) -> None:
        """Seed fake device rows for unconstrained/offscreen UI demonstrations."""
        self._device_item_type.add_to_list(
            self.ui.available_device_list,
            id=self.texts.placeholder_primary_device_id,
            text=self.texts.placeholder_primary_device,
            type="available",
            device_kind="mobile",
            badge="trusted",
            operating_system=self.texts.placeholder_operating_system,
            location=self.texts.placeholder_location_primary,
            last_connection=self.texts.placeholder_last_connection_active,
        )
        self._device_item_type.add_to_list(
            self.ui.available_device_list,
            id=self.texts.placeholder_secondary_device_id,
            text=self.texts.placeholder_secondary_device,
            type="available",
            device_kind="mobile",
            badge="trusted",
            operating_system=self.texts.placeholder_operating_system,
            location=self.texts.placeholder_location_primary,
            last_connection=self.texts.placeholder_last_connection_recent,
        )
        self._device_item_type.add_to_list(
            self.ui.available_device_list,
            id=self.texts.placeholder_unknown_device_id,
            text=self.texts.placeholder_unknown_device,
            type="available",
            device_kind="mobile",
            badge="new",
            operating_system=self.texts.placeholder_operating_system,
            location=self.texts.placeholder_location_secondary,
            last_connection=self.texts.placeholder_last_connection_old,
            alert_highlight=True,
        )
        self._on_available_device_list_model_changed()

    @Slot()
    def extend(self: Self) -> None:
        """Expand all device rows to show extended metadata and actions."""
        self._is_extended = True
        self._sync_available_device_item_presentation_state()

    @Slot()
    def shorten(self: Self) -> None:
        """Collapse all device rows back to their compact presentation."""
        self._is_extended = False
        self._sync_available_device_item_presentation_state()

    @property
    def available_device_list(self: Self) -> List:
        """Return the available-device list widget."""
        return self.ui.available_device_list
