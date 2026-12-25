"""Everything that runs beside each other in the daemon, and who has to end it.

A task that nobody holds can vanish at any moment, and one that nobody waits for fails without
a word. So each has a name, belongs to a group that is ended together, and is held until it
is really over.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class TaskGroupName(StrEnum):
    PARTS = "parts"
    """What goes on for as long as Cortex runs."""
    LINK = "link"
    """What holds the connection to the other Macs of this person. They are told last."""
    TRANSPORT = "transport"
    BACKGROUND = "background"
    """What was begun once, and is over at some time."""
    LIFECYCLE = "lifecycle"


class TaskSupervisor:
    """``on_failure`` hears the name of a critical task that has failed, or is over although
    nobody expects it to be."""

    def __init__(self, on_failure: Callable[[str], None]) -> None:
        self._on_failure = on_failure
        self._groups: dict[asyncio.Task[Any], TaskGroupName] = {}
        self._critical: set[asyncio.Task[Any]] = set()

    def spawn(
        self,
        work: Coroutine[Any, Any, Any],
        *,
        name: str,
        group: TaskGroupName,
        critical: bool = False,
    ) -> asyncio.Task[Any]:
        task: asyncio.Task[Any] = asyncio.create_task(work, name=name)
        self._groups[task] = group
        if critical:
            self._critical.add(task)
        task.add_done_callback(self._is_over)
        return task

    def tasks(self, group: TaskGroupName) -> tuple[asyncio.Task[Any], ...]:
        """Those of this group that are not over yet."""

        return tuple(task for task, its in self._groups.items() if its is group)

    def let_end(self, group: TaskGroupName) -> tuple[asyncio.Task[Any], ...]:
        """From now on nobody is told if one of them is over. Returns them."""

        ending = self.tasks(group)
        self._critical.difference_update(ending)
        return ending

    async def cancel(self, group: TaskGroupName, *, timeout: float) -> None:
        """End all of them, and wait for that, but not for longer. Whatever takes longer is
        held on to all the same, and ends when it can."""

        ending = self.let_end(group)
        for task in ending:
            task.cancel()
        if not ending:
            return
        _, late = await asyncio.wait(ending, timeout=timeout)
        if late:
            logger.error(
                "Still at work after %.1f s: %s",
                timeout, ", ".join(sorted(task.get_name() for task in late)),
            )  # fmt: skip

    def _is_over(self, task: asyncio.Task[Any]) -> None:
        del self._groups[task]
        critical = task in self._critical
        self._critical.discard(task)
        if task.cancelled():
            return
        if (error := task.exception()) is not None:
            logger.error("%s has failed", task.get_name(), exc_info=error)
        if critical:
            self._on_failure(task.get_name())


__all__ = ["TaskGroupName", "TaskSupervisor"]
