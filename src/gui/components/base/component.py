"""Shared lifecycle for GUI components."""

from __future__ import annotations

from abc import ABC, ABCMeta
from typing import Self

from PySide6.QtCore import QObject

from gui.constants.colors import Theme


class QtABCMeta(type(QObject), ABCMeta):  # type: ignore[misc]
    """Merges QObject's metaclass with abc.ABCMeta so Qt widgets can inherit from Component."""

    pass


class Component(ABC, metaclass=QtABCMeta):
    """Give components a predictable initialization order with optional hooks."""

    def _finalize_ui_hooks(self: Self) -> None:
        """Run the standard UI hook sequence after widget construction."""
        self._set_size_policy()
        self._set_alignment()
        self._connect_signals()

    def _set_size_policy(self: Self) -> None:
        """Retain the native Qt size policy unless the component needs custom sizing."""

    def _set_alignment(self: Self) -> None:
        """Retain Qt's layout alignment unless the component owns a custom layout."""

    def _connect_signals(self: Self) -> None:
        """Leave native signals untouched for components with no internal actions."""

    def apply_theme_icons(self: Self, theme: Theme) -> None:
        """Allow theme refreshes on components that render no theme-sensitive icons."""
