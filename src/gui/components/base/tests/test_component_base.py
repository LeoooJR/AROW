"""Tests for the component base lifecycle."""

from __future__ import annotations

from typing import Self

import pytest
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from gui.components.base import Component

pytestmark = pytest.mark.usefixtures("qapp")


class DummyComponent(QWidget, Component):
    """Concrete component used to verify the base hook sequence."""

    def __init__(self: Self) -> None:
        """Record initialization hooks so their actual call order can be verified."""
        super().__init__()
        self.calls: list[str] = []
        self._finalize_ui_hooks()

    def _set_size_policy(self: Self) -> None:
        self.calls.append("size")

    def _set_alignment(self: Self) -> None:
        self.calls.append("alignment")

    def _connect_signals(self: Self) -> None:
        self.calls.append("signals")

    def apply_theme_icons(self: Self, theme) -> None:
        self.calls.append(f"theme:{theme}")


class ExplodingComponent(DummyComponent):
    """Component whose first hook fails."""

    def _set_size_policy(self: Self) -> None:
        raise RuntimeError("size failed")


def test_component_finalize_runs_hooks_in_order(qtbot: QtBot) -> None:
    component = DummyComponent()
    qtbot.addWidget(component)

    assert component.calls == ["size", "alignment", "signals"]


def test_component_finalize_propagates_hook_failures() -> None:
    with pytest.raises(RuntimeError, match="size failed"):
        ExplodingComponent()
