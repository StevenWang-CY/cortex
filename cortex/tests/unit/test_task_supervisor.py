"""Whatever runs is held until it is over, and whoever has to know hears how it ended."""

from __future__ import annotations

import asyncio
import gc
import weakref

import pytest

from cortex.application.task_supervisor import TaskGroupName, TaskSupervisor
from cortex.tests.support.socket import settled

PARTS, BACKGROUND = TaskGroupName.PARTS, TaskGroupName.BACKGROUND


@pytest.fixture
def failed() -> list[str]:
    return []


@pytest.fixture
def tasks(failed: list[str]) -> TaskSupervisor:
    return TaskSupervisor(failed.append)


async def for_ever() -> None:
    await asyncio.Event().wait()


async def fails() -> None:
    raise RuntimeError("no database")


async def is_over() -> None:
    return None


@pytest.mark.parametrize("ends", [fails, is_over])
async def test_a_task_that_everything_needs_is_missed_however_it_ends(
    tasks: TaskSupervisor, failed: list[str], ends: object
) -> None:
    tasks.spawn(for_ever(), name="other", group=PARTS, critical=True)
    tasks.spawn(ends(), name="http", group=PARTS, critical=True)  # type: ignore[operator]
    await settled()
    assert failed == ["http"]
    assert [task.get_name() for task in tasks.tasks(PARTS)] == ["other"]
    await tasks.cancel(PARTS, timeout=1)
    assert failed == ["http"], "whoever is ended is not missed"


async def test_what_fails_is_in_the_log_with_its_name(
    tasks: TaskSupervisor, failed: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    tasks.spawn(fails(), name="withdraw", group=BACKGROUND)
    await settled()
    [said] = caplog.records
    assert said.getMessage() == "withdraw has failed"
    assert said.exc_info is not None and "no database" in str(said.exc_info[1])
    assert failed == []


async def test_nobody_is_told_of_an_end_that_is_expected(
    tasks: TaskSupervisor, failed: list[str]
) -> None:
    enough = asyncio.Event()

    async def serves() -> None:
        await enough.wait()

    serving = tasks.spawn(serves(), name="http", group=PARTS, critical=True)
    assert tasks.let_end(PARTS) == (serving,)
    enough.set()
    await serving
    await settled()
    assert failed == []


async def test_only_one_group_ends(tasks: TaskSupervisor) -> None:
    loop = tasks.spawn(for_ever(), name="loop", group=PARTS)
    once = tasks.spawn(for_ever(), name="once", group=BACKGROUND)
    await tasks.cancel(BACKGROUND, timeout=1)
    assert once.cancelled() and not loop.done()
    await tasks.cancel(PARTS, timeout=1)


async def test_nobody_waits_longer_than_was_said_and_nothing_is_lost(
    tasks: TaskSupervisor, caplog: pytest.LogCaptureFixture
) -> None:
    release = asyncio.Event()

    async def writes_to_the_end() -> None:
        try:
            await for_ever()
        finally:
            await release.wait()

    writing = tasks.spawn(writes_to_the_end(), name="sessions", group=PARTS)
    await settled()
    async with asyncio.timeout(1):
        await tasks.cancel(PARTS, timeout=0.01)
    assert tasks.tasks(PARTS) == (writing,)
    assert "sessions" in caplog.text
    release.set()
    await asyncio.wait({writing})
    await settled()
    assert tasks.tasks(PARTS) == ()


async def test_what_is_over_leaves_nothing_behind(tasks: TaskSupervisor) -> None:
    class Plan:
        pass

    async def finds() -> Plan:
        return Plan()

    found = [weakref.ref(await tasks.spawn(finds(), name="once", group=BACKGROUND)) for _ in range(50)]
    await settled()
    gc.collect()
    assert [reference() for reference in found] == [None] * 50
