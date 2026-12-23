"""Recurring Qt-timer scheduling for async controller jobs."""

from __future__ import annotations

import functools
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Self

from PySide6.QtCore import QTimer

from controller.helper import repeat
from controller.runner import (
    JobHandler,
    JobSpecification,
    ProgressEvent,
)
from logger import logger


@dataclass(frozen=True, slots=True)
class CronJob:
    """Immutable declaration for a recurring async job."""

    interval_ms: int
    specification: JobSpecification
    on_completed: Callable[[Any], None] | None = None
    on_failed: Callable[[Any], None] | None = None
    on_cancelled: Callable[[], None] | None = None
    on_progress: Callable[[ProgressEvent], None] | None = None


CronSubmitter = Callable[[CronJob], JobHandler | None]


class CronManager:
    """Declare recurring jobs and activate their Qt timers in one commit."""

    def __init__(self: Self, submit: CronSubmitter) -> None:
        """Initialize a scheduler around an asynchronous job submitter.

        Args:
            submit: Callback that submits each recurring job.
        """
        self._submit = submit
        self._declarations: dict[str, CronJob] = {}
        self._timers: dict[str, QTimer] = {}
        self._committed = False
        self._paused = False
        self._stopped = False

    def declare(self: Self, job: CronJob) -> None:
        """Register *job* without starting its timer."""
        if self._committed:
            raise RuntimeError("cron jobs cannot be declared after commit")
        if job.interval_ms <= 0:
            raise ValueError("cron job interval_ms must be positive")
        name = job.specification.name
        if not name.strip():
            raise ValueError("cron job name must not be empty")
        if name in self._declarations:
            raise ValueError(f"cron job {name!r} is already declared")
        self._declarations[name] = job

    def commit(self: Self) -> None:
        """Start every declared job; the first run follows one full interval."""
        if self._committed:
            raise RuntimeError("cron jobs are already committed")
        self._committed = True
        self._activate_timers()

    def _activate_timers(self: Self) -> None:
        """Create timers for every declaration while scheduling is active."""
        for name, job in self._declarations.items():
            self._timers[name] = repeat(job.interval_ms)(
                functools.partial(self._run, job)
            )

    def pause(self: Self) -> None:
        """Temporarily suspend every timer while preserving declarations."""
        if self._stopped or self._paused:
            return
        self._paused = True
        for timer in self._timers.values():
            timer.stop()
        self._timers.clear()

    def resume(self: Self) -> None:
        """Resume a previously paused committed schedule."""
        if self._stopped:
            raise RuntimeError("stopped cron jobs cannot be resumed")
        if not self._committed:
            raise RuntimeError("cron jobs must be committed before resume")
        if not self._paused:
            return
        self._paused = False
        self._activate_timers()

    def stop(self: Self) -> None:
        """Stop and release all active timers. Safe to call repeatedly."""
        self._stopped = True
        self._paused = False
        for timer in self._timers.values():
            timer.stop()
        self._timers.clear()

    def _run(self: Self, job: CronJob) -> None:
        """Keep paused or stopped cron ticks from scheduling new worker jobs."""
        if self._stopped or self._paused:
            return
        try:
            self._submit(job)
        except Exception:
            logger.exception(
                "Recurring async job submission failed",
                job_name=job.specification.name,
                interval_ms=job.interval_ms,
            )
