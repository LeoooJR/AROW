from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget


class VerticalLayoutWrapper(QFrame):
    """Frame wrapper that owns a configured vertical layout."""

    @dataclass(frozen=True)
    class Text:
        """Reserved for future user-visible strings on this wrapper."""

        pass

    @dataclass
    class UI:
        """Reserved for future explicit child references on this wrapper."""

        pass

    def __init__(
        self: Self,
        parent: QWidget,
        widgets: QWidget | Sequence[QWidget] = (),
        spacing: int = 0,
        margins: tuple = (0, 0, 0, 0),
        *,
        stretch_at_beginning: bool = False,
        stretch_at_end: bool = False,
    ) -> None:
        """Lay out one or more widgets in a vertical column.

        Args:
            parent: Qt parent for this frame.
            widgets: Single widget or sequence of widgets to stack vertically.
            spacing: Pixels between consecutive widgets.
            margins: Layout contents margins (left, top, right, bottom).
            stretch_at_beginning: When True, insert a stretch before the widgets.
            stretch_at_end: When True, insert a stretch after the widgets.
        """

        super().__init__(parent)

        self.texts = VerticalLayoutWrapper.Text()
        self.ui = VerticalLayoutWrapper.UI()

        self.setProperty("vertical-layout-wrapper", True)
        layout = QVBoxLayout()
        layout.setContentsMargins(*margins)
        layout.setSpacing(spacing)

        if stretch_at_beginning:
            layout.addStretch()

        if isinstance(widgets, Sequence):
            for widget in widgets:
                layout.addWidget(widget)
        else:
            layout.addWidget(widgets)

        if stretch_at_end:
            layout.addStretch()

        self.setLayout(layout)

    def add_widget(self: Self, widget: QWidget) -> None:
        """Append a widget to the bottom of the vertical layout.

        Args:
            widget: Child widget to add.
        """
        self.layout().addWidget(widget)

    def get_layout(self: Self) -> QVBoxLayout:
        """Return the owned vertical layout."""
        return self.layout()

    def get_widgets(self: Self) -> list[QWidget]:
        """Return the widgets currently held by the vertical layout."""
        return [self.layout().itemAt(i).widget() for i in range(self.layout().count())]


class HorizontalLayoutWrapper(QFrame):
    """Frame wrapper that owns a configured horizontal layout."""

    @dataclass(frozen=True)
    class Text:
        """Reserved for future user-visible strings on this wrapper."""

        pass

    @dataclass
    class UI:
        """Reserved for future explicit child references on this wrapper."""

        pass

    def __init__(
        self: Self,
        parent: QWidget,
        widgets: QWidget | Sequence[QWidget] = (),
        spacing: int = 0,
        margins: tuple = (0, 0, 0, 0),
        *,
        stretch_at_beginning: bool = False,
        stretch_at_end: bool = False,
    ) -> None:
        """Lay out one or more widgets in a horizontal row.

        Args:
            parent: Qt parent for this frame.
            widgets: Single widget or sequence of widgets to place left-to-right.
            spacing: Pixels between consecutive widgets.
            margins: Layout contents margins (left, top, right, bottom).
            stretch_at_beginning: When True, insert a stretch before the widgets.
            stretch_at_end: When True, insert a stretch after the widgets.
        """

        super().__init__(parent)

        self.texts = HorizontalLayoutWrapper.Text()
        self.ui = HorizontalLayoutWrapper.UI()

        self.setProperty("horizontal-layout-wrapper", True)
        layout = QHBoxLayout()
        layout.setContentsMargins(*margins)
        layout.setSpacing(spacing)

        if stretch_at_beginning:
            layout.addStretch()

        if isinstance(widgets, Sequence):
            for widget in widgets:
                layout.addWidget(widget)
        else:
            layout.addWidget(widgets)

        if stretch_at_end:
            layout.addStretch()

        self.setLayout(layout)

    def add_widget(self: Self, widget: QWidget) -> None:
        """Append a widget to the right end of the horizontal layout.

        Args:
            widget: Child widget to add.
        """
        self.layout().addWidget(widget)

    def get_layout(self: Self) -> QHBoxLayout:
        """Return the owned horizontal layout."""
        return self.layout()

    def get_widgets(self: Self) -> list[QWidget]:
        """Return the widgets currently held by the horizontal layout."""
        return [self.layout().itemAt(i).widget() for i in range(self.layout().count())]


class GridLayoutWrapper(QFrame):
    """Frame wrapper that owns a configured grid layout."""

    @dataclass(frozen=True)
    class Text:
        """Reserved for future user-visible strings on this wrapper."""

        pass

    @dataclass
    class UI:
        """Reserved for future explicit child references on this wrapper."""

        pass

    def __init__(
        self: Self,
        parent: QWidget,
        widgets: QWidget | Sequence[tuple[QWidget, int, int]] = (),
        spacing: int = 0,
        margins: tuple = (0, 0, 0, 0),
        alignment: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignCenter,
    ) -> None:
        """Lay out widgets on a grid with optional per-cell alignment.

        Args:
            parent: Qt parent for this frame.
            widgets: Single widget or list of (widget, row, column) tuples.
            spacing: Pixels between grid cells.
            margins: Layout contents margins (left, top, right, bottom).
            alignment: Alignment flag applied when adding each widget to the grid.
        """

        super().__init__(parent)

        self.texts = GridLayoutWrapper.Text()
        self.ui = GridLayoutWrapper.UI()

        self.setProperty("grid-layout-wrapper", True)
        layout = QGridLayout()
        layout.setContentsMargins(*margins)
        layout.setSpacing(spacing)

        if isinstance(widgets, Sequence):
            for widget, row, column in widgets:
                layout.addWidget(widget, row, column, alignment=alignment)
        else:
            layout.addWidget(widgets)

        self.setLayout(layout)

    def add_widget(
        self: Self,
        widget: QWidget,
        row: int,
        column: int,
        alignment: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignCenter,
    ) -> None:
        """Place a widget at the given grid cell.

        Args:
            widget: Child widget to add.
            row: Zero-based grid row.
            column: Zero-based grid column.
            alignment: Alignment within the cell.
        """
        self.layout().addWidget(widget, row, column, alignment=alignment)

    def get_layout(self: Self) -> QGridLayout:
        """Return the owned grid layout."""
        return self.layout()

    def get_widgets(self: Self) -> list[tuple[QWidget, int, int]]:
        """Return widgets and their current grid coordinates."""
        return [
            (
                self.layout().itemAt(i).widget(),
                self.layout().row(i),
                self.layout().column(i),
            )
            for i in range(self.layout().count())
        ]
