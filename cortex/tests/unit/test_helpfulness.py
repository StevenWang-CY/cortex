"""What became of the suggestions of each rule, read out of the journal and counted once."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from cortex.services.eval.helpfulness import KEY, OUTCOMES, Helpfulness, Outcome, what_became_of
from cortex.tests.unit.transaction_desk import MINUTE_MS, Desk


class Memory:
    def __init__(self) -> None:
        self.kept: dict[str, dict[str, Any]] = {}

    async def get_json(self, key: str) -> dict[str, Any] | None:
        return self.kept.get(key)

    async def set_json(self, key: str, value: dict[str, Any]) -> None:
        # What is stored does not change with what somebody goes on counting.
        self.kept[key] = {name: dict(what) for name, what in value.items()}


# -- what the journal says --------------------------------------------------

Story = Callable[[Desk], Awaitable[Any]]


async def _nobody_decides(desk: Desk) -> None:
    return None


async def _pressed(desk: Desk) -> None:
    await desk.agree()


async def _done(desk: Desk) -> None:
    await desk.say(await desk.agree(), docs="made")


async def _kept(desk: Desk) -> None:
    await _done(desk)
    desk.wait(5 * MINUTE_MS)
    await desk.coordinator.close_what_is_over()


async def _undone(desk: Desk) -> None:
    await _done(desk)
    undo = await desk.undo()
    assert undo is not None
    await desk.say(undo, docs="undone")


async def _undo_not_answered(desk: Desk) -> None:
    await _done(desk)
    await desk.undo()


async def _switched_off_afterwards(desk: Desk) -> None:
    """Whoever switches this kind of change off wants what it has done back."""

    await _done(desk)
    await desk.ladder.withdraw()
    await desk.coordinator.close_what_is_over()


async def _undo_that_failed(desk: Desk) -> None:
    await _done(desk)
    undo = await desk.undo()
    assert undo is not None
    await desk.say(undo, docs="stuck")


async def _failed(desk: Desk) -> None:
    await desk.say(await desk.agree(), docs="failed")


async def _failed_and_left(desk: Desk) -> None:
    await _failed(desk)
    desk.wait(6 * MINUTE_MS)
    await desk.coordinator.close_what_is_over()


async def _not_answered(desk: Desk) -> None:
    await desk.agree()
    desk.wait(5 * MINUTE_MS)
    await desk.coordinator.close_what_is_over()


async def _turned_down(desk: Desk) -> None:
    await desk.coordinator.abandon("int_1", "turned_down")


async def _run_out(desk: Desk) -> None:
    desk.wait(6 * MINUTE_MS)
    await desk.coordinator.close_what_is_over()


async def _paused(desk: Desk) -> None:
    await desk.coordinator.abandon("int_1", "paused")


async def _restarted(desk: Desk) -> None:
    await desk.restart()


@pytest.mark.parametrize(
    ("story", "outcome"),
    [
        (_nobody_decides, None),
        (_pressed, None),
        (_done, None),
        (_kept, "kept"),
        (_undone, "undone"),
        (_undo_not_answered, "undone"),
        (_switched_off_afterwards, "undone"),
        (_undo_that_failed, "undone"),
        (_failed, "failed"),
        (_failed_and_left, "failed"),
        (_not_answered, "failed"),
        (_turned_down, "turned_down"),
        (_run_out, "run_out"),
        (_paused, None),
        (_restarted, None),
    ],
)
async def test_the_journal_says_what_became_of_it(story: Story, outcome: Outcome | None) -> None:
    desk = await Desk.open()
    await story(desk)
    assert what_became_of(await desk.transaction()) == outcome


# -- counting ---------------------------------------------------------------


async def test_every_rule_has_its_own_numbers() -> None:
    counted = Helpfulness(Memory())
    ends: list[tuple[str, str, Outcome | None]] = [
        ("a", "same error", "kept"),
        ("b", "same error", "undone"),
        ("c", "same error", "run_out"),
        ("d", "adrift", "turned_down"),
        ("e", "adrift", None),
    ]
    for name, rule, outcome in ends:
        await counted.shown(name, rule)
        await counted.ended(name, outcome)
    nothing = dict.fromkeys(OUTCOMES, 0)
    assert counted.summary() == {
        "adrift": {**nothing, "shown": 2, "done": 0, "turned_down": 1},
        "same error": {**nothing, "shown": 3, "done": 2, "kept": 1, "undone": 1, "run_out": 1},
    }


async def test_an_end_counts_once_however_often_it_is_said() -> None:
    counted = Helpfulness(Memory())
    await counted.shown("a", "adrift")
    await counted.ended("a", "kept")
    await counted.ended("a", "kept")
    await counted.ended("nobody knows it", "kept")
    assert counted.summary()["adrift"]["kept"] == 1


async def test_the_numbers_and_what_is_open_outlive_the_process() -> None:
    memory = Memory()
    before = Helpfulness(memory)
    await before.shown("a", "adrift")
    await before.ended("a", "kept")
    await before.shown("b", "same error")
    after = Helpfulness(memory)
    await after.load()
    assert dict(after.open) == {"b": "same error"}
    assert after.summary() == before.summary()
    await after.ended("b", "undone")
    assert memory.kept[KEY]["open"] == {}


async def test_what_somebody_asked_for_is_remembered_and_not_counted() -> None:
    memory = Memory()
    before = Helpfulness(memory)
    await before.shown("a", "")
    after = Helpfulness(memory)
    await after.load()
    assert dict(after.open) == {"a": ""}
    await after.ended("a", "kept")
    assert (dict(after.open), after.summary()) == ({}, {})


async def test_nothing_was_counted_yet() -> None:
    counted = Helpfulness(Memory())
    await counted.load()
    assert counted.summary() == {}
