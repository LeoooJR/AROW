"""Qt timer helpers for controller callbacks."""

from collections.abc import Callable

from PySide6.QtCore import QTimer

TimerCallback = Callable[[], object]


def delay(ms: int) -> Callable[[TimerCallback], QTimer]:
    """Schedule a one-shot callback on the Qt event loop and return its timer."""
    return _timer_factory(ms, single_shot=True)


def _timer_factory(ms: int, *, single_shot: bool) -> Callable[[TimerCallback], QTimer]:
    """Capture the interval and repetition policy before binding a callback."""

    def start_timer(callback: TimerCallback) -> QTimer:
        """Return a live timer the caller can stop when its work is finished."""
        timer = QTimer()
        timer.setSingleShot(single_shot)
        timer.timeout.connect(callback)
        timer.start(ms)
        return timer

    return start_timer


def watchdog(ms: int) -> Callable[[TimerCallback], QTimer]:
    """Schedule a timeout whose timer can be stopped when the watched work finishes."""
    return _timer_factory(ms, single_shot=True)


def repeat(ms: int) -> Callable[[TimerCallback], QTimer]:
    """Schedule regular callbacks until the caller stops the returned timer."""
    return _timer_factory(ms, single_shot=False)
