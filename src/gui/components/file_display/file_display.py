"""File summary row display component."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Self

from PySide6.QtCore import Qt, QTimer, Slot
from PySide6.QtGui import QFontMetrics, QResizeEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from shiboken6 import isValid

from gui.components.base.component import Component
from gui.components.buttons.tool_button import ToolButton
from gui.components.dialogs.file_dialog import FileSaveDialog
from gui.components.labels.helper_text import HelperText
from gui.components.media import get_svg_size
from gui.components.media.svg import SVG
from gui.constants.colors import Theme
from gui.constants.icons import GenericIcons, icon_qt_path, icon_qt_path_for_theme
from gui.constants.settings import Settings
from gui.signals import signals
from logger import logger


class File(QWidget, Component):
    """
    Widget that displays a file (icon, name, format). Styled via stylesheet (file-display, file-icon-wrapper, file-name).
    Filename is elided with ellipsis when too long. Do not add a close button.
    """

    @dataclass(frozen=True)
    class Text:
        """File row labels and save-as tooltip."""

        file_name: str = ""
        file_type: str = ""
        date_text: str | None = None
        save_as_tooltip: Final[str] = "Save as"

    @dataclass
    class UI:
        """Reserved for future explicit child references on the file row."""

        pass

    def __init__(
        self: Self,
        parent: QWidget | None,
        file_name: str,
        file_type: str,
        *,
        file_save: bool = False,
        date_text: str | None = None,
    ) -> None:
        """Render a file summary row with optional save-as affordance.

        Args:
            parent: Optional Qt parent widget for lifetime and hierarchy.
            file_name: Display name for the file.
            file_type: Short type label (e.g. extension category).
            file_save: When True, show a save-as tool button.
            date_text: Optional secondary date/session metadata.
        """
        super().__init__(parent)
        self.texts = File.Text(
            file_name=file_name, file_type=file_type, date_text=date_text
        )
        self.ui = File.UI()

        self.setProperty("file", True)
        self.setObjectName("file-display")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._file_name = file_name
        self._file_save = file_save
        self._date_text = date_text

        layout = QHBoxLayout()
        layout.setContentsMargins(*Settings.SPACING.MARGIN_SMALL)
        layout.setSpacing(Settings.SPACING.ICON_SPACING)

        file_icon_wrapper = QWidget(self)
        file_icon_wrapper.setObjectName("file-icon-wrapper")
        file_icon_wrapper.setLayout(QVBoxLayout())
        file_icon_wrapper.layout().setContentsMargins(0, 0, 0, 0)
        file_icon = SVG(icon_qt_path(GenericIcons.FILE), file_icon_wrapper)
        file_icon.setFixedSize(get_svg_size(Settings.FONT.SIZE_DEFAULT))
        file_icon_wrapper.layout().addWidget(file_icon)
        file_icon_wrapper.layout().setAlignment(file_icon, Qt.AlignmentFlag.AlignCenter)
        self._file_icon = file_icon
        layout.addWidget(file_icon_wrapper)
        layout.setAlignment(
            file_icon_wrapper,
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
        )

        file_description = QWidget(self)
        file_description.setObjectName("file-description")
        file_description.setLayout(QVBoxLayout())
        file_description.layout().setContentsMargins(0, 0, 0, 0)
        file_description.layout().setSpacing(2)
        file_name_label = QLabel(file_name, file_description)
        file_name_label.setObjectName("file-name")
        file_name_label.setWordWrap(False)
        file_description.layout().addWidget(file_name_label)
        file_description.layout().setAlignment(
            file_name_label, Qt.AlignmentFlag.AlignLeft
        )

        file_type_label = HelperText(file_description, file_type.upper())
        file_type_label.setObjectName("file-type")
        file_description.layout().addWidget(file_type_label)
        file_description.layout().setAlignment(
            file_type_label, Qt.AlignmentFlag.AlignLeft
        )
        file_date_label: HelperText | None = None
        if date_text:
            file_date_label = HelperText(file_description, date_text)
            file_date_label.setObjectName("file-date")
            file_date_label.setProperty("file-date", True)
            file_description.layout().addWidget(file_date_label)
            file_description.layout().setAlignment(
                file_date_label, Qt.AlignmentFlag.AlignLeft
            )
        self._file_description = file_description
        self._file_type_label = file_type_label
        self._file_date_label = file_date_label
        layout.addWidget(file_description, 1)
        layout.setAlignment(
            file_description, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        )

        if self._file_save:
            save_as_button = ToolButton(
                self,
                icon=GenericIcons.SAVE_AS,
                tooltip=self.texts.save_as_tooltip,
            )
            layout.addWidget(save_as_button)
            layout.setAlignment(save_as_button, Qt.AlignmentFlag.AlignRight)
            self._save_as_button = save_as_button

        self._file_name_label = file_name_label
        self.setLayout(layout)
        self._pending_name_elide_update: bool = False
        self._pending_name_elide_retry: bool = False
        self._finalize_ui_hooks()

    def _connect_signals(self: Self) -> None:
        """Expose the save action only on rows that own an enabled save button."""
        if hasattr(self, "_save_as_button"):
            self._save_as_button.clicked.connect(self._on_save_as_button_clicked)

    def apply_theme_icons(self: Self, theme: Theme) -> None:
        """Refresh file-row icons for the active theme."""
        self._file_icon.set_path(
            icon_qt_path_for_theme(theme, member=GenericIcons.FILE)
        )
        if hasattr(self, "_save_as_button"):
            self._save_as_button.apply_theme_icons(theme)

    ### Slots ###

    @Slot()
    def _on_save_as_button_clicked(self: Self) -> None:
        """Handle the save as button click event."""
        dialog = FileSaveDialog(self)
        if dialog.exec():
            filename: list[str] = dialog.selectedFiles()
            if filename:
                selected_path = filename[0]
                logger.info("Activity log file selected", path=selected_path)
                signals.ACTIVITY_LOG.ActivityLogFileUpdateRequested.emit(selected_path)

    def resizeEvent(self: Self, event: QResizeEvent) -> None:
        """Refresh elided file text after the widget is resized."""
        super().resizeEvent(event)
        self.refresh_display()

    def refresh_display(self: Self) -> None:
        """Refresh filename/type layout after parent geometry changes."""
        if not isValid(self):
            return
        if not self._file_name or not self._file_name_label:
            return
        if not isValid(self._file_name_label):
            return

        if self._file_name_label.text() != self._file_name:
            self._file_name_label.setText(self._file_name)

        for widget in (self, self._file_description, self._file_name_label):
            if widget.layout() is not None:
                widget.layout().activate()
            widget.updateGeometry()

        if not self._pending_name_elide_update:
            self._pending_name_elide_update = True
            QTimer.singleShot(0, self._update_file_name_display)

    def _file_name_available_width(self: Self) -> int:
        """Best-effort content width for filename elision."""
        widths: list[int] = []
        if isValid(self._file_name_label):
            widths.append(self._file_name_label.width())
        if isValid(self._file_description):
            widths.append(self._file_description.contentsRect().width())
        positive_widths = [width for width in widths if width > 0]
        return min(positive_widths) if positive_widths else 0

    @Slot()
    def _update_file_name_display(self: Self) -> None:
        """Elide long file names after layout while preserving the original value."""
        self._pending_name_elide_update = False
        if not isValid(self):
            return
        if not self._file_name or not self._file_name_label:
            return
        if not isValid(self._file_name_label):
            return

        fm = QFontMetrics(self._file_name_label.font())
        available_w = self._file_name_available_width()
        if (
            available_w <= 0
            or not self.isVisible()
            or not self._file_name_label.isVisible()
        ):
            if self._file_name_label.text() != self._file_name:
                self._file_name_label.setText(self._file_name)
            if (
                self.isVisible()
                and self._file_name_label.isVisible()
                and not self._pending_name_elide_retry
            ):
                self._pending_name_elide_retry = True
                self._pending_name_elide_update = True
                QTimer.singleShot(0, self._update_file_name_display)
            return
        self._pending_name_elide_retry = False

        # Only elide when the full text doesn't fit in the current available width.
        # This preserves short filenames when there is enough space.
        full_text_w = fm.horizontalAdvance(self._file_name)
        fudge_px = Settings.SPACING.XS  # small margin for sub-pixel/font rounding
        if full_text_w <= available_w - fudge_px:
            if self._file_name_label.text() != self._file_name:
                self._file_name_label.setText(self._file_name)
            return

        elided = fm.elidedText(
            self._file_name, Qt.TextElideMode.ElideRight, available_w
        )
        if self._file_name_label.text() != elided:
            self._file_name_label.setText(elided)

    def set_file_display(
        self: Self, file_name: str, file_type: str, date_text: str | None = None
    ) -> None:
        """Update the displayed file name and type (labels and elision state)."""
        self._file_name = file_name
        self._date_text = date_text
        self.texts = File.Text(
            file_name=file_name, file_type=file_type, date_text=date_text
        )
        self._file_type_label.setText(file_type.upper())
        if date_text:
            if self._file_date_label is None:
                self._file_date_label = HelperText(self._file_description, date_text)
                self._file_date_label.setObjectName("file-date")
                self._file_date_label.setProperty("file-date", True)
                self._file_description.layout().addWidget(self._file_date_label)
            else:
                self._file_date_label.setText(date_text)
            self._file_date_label.setVisible(True)
        elif self._file_date_label is not None:
            self._file_date_label.setVisible(False)
        self._pending_name_elide_retry = False
        self.refresh_display()
