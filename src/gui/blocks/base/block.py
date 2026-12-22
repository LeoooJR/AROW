"""Abstract base for GUI blocks."""

from __future__ import annotations

from abc import ABC, ABCMeta, abstractmethod
from typing import Self

from PySide6.QtCore import QObject

from gui.constants.colors import Theme


class QtABCMeta(type(QObject), ABCMeta):  # type: ignore[misc]
    """Merge QObject's metaclass with abc.ABCMeta for Qt-backed blocks."""

    pass


class Block(ABC, metaclass=QtABCMeta):
    """Abstract base for widgets composed from multiple GUI components."""

    def _finalize_ui_hooks(self: Self) -> None:
        """Run the standard UI hook sequence after widget construction."""
        self._set_size_policy()
        self._set_alignment()
        self._connect_signals()

    @abstractmethod
    def _set_size_policy(self: Self) -> None:
        """Set the size policy for elements composing the block."""
        ...

    @abstractmethod
    def _set_alignment(self: Self) -> None:
        """Set the alignment for elements composing the block."""
        ...

    @abstractmethod
    def _connect_signals(self: Self) -> None:
        """Connect signals for elements composing the block."""
        ...

    @abstractmethod
    def apply_theme_icons(self: Self, theme: Theme) -> None:
        """Apply theme icons to elements composing the block."""
        ...
