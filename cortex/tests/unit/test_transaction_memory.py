"""Memory never runs ahead of the disk, and nothing that was erased comes back."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Any

import pytest
from countermand.coordinator import CLOSED
from pydantic import ValidationError

from cortex.libs.schemas.intervention_transaction import AuthorizationDenied
from cortex.services.intervention_engine import records
from cortex.services.intervention_engine.transaction import InterventionTransactionCoordinator
from cortex.tests.unit.transaction_desk import BROWSER, MINUTE_MS, Desk

DAY_MS = 86_400_000
Move = Callable[[Desk], Awaitable[Any]]


async def _applied(desk: Desk) -> None:
    await desk.say(await desk.agree(), docs="made")


async def _under_way(desk: Desk) -> None:
    desk.command = await desk.agree()  # type: ignore[attr-defined]


async def _permitted(desk: Desk) -> None:
    desk.command = await desk.press("docs")  # type: ignore[attr-defined]


async def _long_applied(desk: Desk) -> None:
    await _applied(desk)
    desk.wait(5 * MINUTE_MS)


async def _stuck(desk: Desk) -> None:
    await _applied(desk)
    undo = await desk.undo()
    assert undo is not None
    await desk.say(undo, docs="stuck")


async def _without_consent(desk: Desk) -> None:
    await _applied(desk)
    await desk.ladder.withdraw()


async def _nothing(desk: Desk) -> None:
    return None


def _grant(desk: Desk) -> str:
    return str(desk.command.authorization.authorization_id)  # type: ignore[attr-defined]


async def _next_offer(desk: Desk) -> Any:
    return await desk.coordinator.register_proposal(desk.propose("int_2", "docs"))


async def _show_next(desk: Desk) -> None:
    await _next_offer(desk)


WRITES: dict[str, tuple[Move, Move]] = {
    "offer": (_nothing, _next_offer),
    "show": (_show_next, lambda d: d.coordinator.mark_delivered("int_2")),
    "agree": (_nothing, lambda d: d.press("docs")),
    "hand out": (_permitted, lambda d: d.hand_out(d.command)),  # type: ignore[attr-defined]
    "hear": (_under_way, lambda d: d.say(d.command, docs="made")),  # type: ignore[attr-defined]
    "give up": (_under_way, lambda d: d.coordinator.give_up(_grant(d))),
    "reach nobody": (_permitted, lambda d: d.coordinator.give_up(_grant(d))),
    "undo": (_applied, lambda d: d.coordinator.undo("int_1")),
    "try again": (_stuck, lambda d: d.coordinator.undo("int_1")),
    "put away": (_applied, lambda d: d.coordinator.put_away("int_1")),
    "turn down": (_nothing, lambda d: d.coordinator.abandon("int_1", "no")),
    "stop": (_under_way, lambda d: d.coordinator.stop()),
    "begin again": (_under_way, lambda d: d.coordinator.begin_again()),
    "keep": (_long_applied, lambda d: d.coordinator.close_what_is_over()),
    "take back": (_without_consent, lambda d: d.coordinator.close_what_is_over()),
}
"""What happens before, and the write itself."""


async def _on_the_disk(desk: Desk) -> dict[str, Any]:
    return dict((await desk.store.load()).transactions)


async def _in_memory(desk: Desk) -> dict[str, Any]:
    """Until when it is open is worked out for whoever asks, and stands nowhere."""

    found = {name: await desk.coordinator.get_transaction(name) for name in ("int_1", "int_2")}
    return {
        name: item.model_copy(update={"open_until_unix_ms": None})
        for name, item in found.items()
        if item is not None
    }


async def _it_all_ends(desk: Desk) -> bool:
    """Everybody answers what they are asked, and time goes by."""

    for _ in range(3):
        for undo in (await desk.ask(BROWSER, just_connected=True)).undos:
            await desk.tell(desk.batch(undo, [desk.receipt(undo, "docs", "undone", attempt=50)]))
        desk.wait(5 * MINUTE_MS)
        await desk.coordinator.close_what_is_over()
    return all(item.stage in CLOSED for item in (await _on_the_disk(desk)).values())


@pytest.mark.parametrize("fail", ["before", "after"])
@pytest.mark.parametrize("write", WRITES)
async def test_after_a_write_that_failed_memory_is_what_the_disk_says(write: str, fail: str) -> None:
    prepare, act = WRITES[write]
    desk = await Desk.open()
    await prepare(desk)
    desk.store.fail = fail
    with pytest.raises(OSError):
        await act(desk)
    assert await _in_memory(desk) == await _on_the_disk(desk)
    assert await _it_all_ends(desk)


@pytest.mark.parametrize("times", [1, 2])
@pytest.mark.parametrize("write", WRITES)
async def test_whoever_stops_waiting_leaves_memory_as_the_disk(write: str, times: int) -> None:
    """At every place where it waits, a write is cancelled once and twice, and somebody
    else is in the queue behind it."""

    prepare, act = WRITES[write]
    for turns in range(20):
        desk = await Desk.open()
        await prepare(desk)
        desk.coordinator = desk._coordinator()  # It has to read first, too.
        cut_short = asyncio.ensure_future(act(desk))
        behind = asyncio.ensure_future(desk.coordinator.get_transaction("int_1"))
        for _ in range(turns):
            await asyncio.sleep(0)
        done = cut_short.done()
        for _ in range(times):
            cut_short.cancel()
            await asyncio.sleep(0)
        with suppress(asyncio.CancelledError):
            await cut_short
        assert await asyncio.wait_for(behind, 1) == await desk.coordinator.get_transaction("int_1")
        assert await _in_memory(desk) == await _on_the_disk(desk), turns
        with suppress(ValueError):  # Perhaps it had happened, and cannot happen twice.
            await act(desk)
        assert await _in_memory(desk) == await _on_the_disk(desk), turns
        assert await _it_all_ends(desk), turns
        if done:
            break
    assert done and turns > 2


@pytest.mark.parametrize("write", WRITES)
async def test_only_what_changed_is_written(write: str) -> None:
    prepare, act = WRITES[write]
    desk = await Desk.open()
    await prepare(desk)
    before, was = len(desk.store.commits), await _on_the_disk(desk)
    await act(desk)
    [(changed, forgotten, firm)] = desk.store.commits[before:]
    now = await _on_the_disk(desk)
    assert changed == [name for name in now if now[name] != was.get(name)] != []
    assert forgotten == []
    assert firm is (write != "show"), "nobody is told of that one"
    assert await _in_memory(desk) == now


async def test_questions_write_nothing() -> None:
    desk = await Desk.open()
    await _applied(desk)
    before = len(desk.store.commits)
    await desk.coordinator.get_transaction("int_1")
    await desk.coordinator.close_what_is_over()
    await desk.coordinator.begin_again()
    await desk.coordinator.stop()
    assert len(desk.store.commits) == before
    await desk.undo()
    assert len(desk.store.commits) == before + 1
    for _ in range(3):
        assert (await desk.ask(BROWSER, just_connected=True)).undos
    assert len(desk.store.commits) == before + 1


async def test_an_undo_that_reached_the_disk_is_not_lost_with_the_error() -> None:
    desk = await Desk.open()
    await _applied(desk)
    desk.store.fail = "after"
    with pytest.raises(OSError):
        await desk.undo()
    assert await desk.state() == "restoring"
    undo = await desk.undo()
    assert undo is not None
    assert (await desk.say(undo, docs="undone")).state == "restored"


async def test_an_undo_that_did_not_reach_the_disk_can_be_asked_for_again() -> None:
    desk = await Desk.open()
    await _applied(desk)
    desk.store.fail = "before"
    with pytest.raises(OSError):
        await desk.undo()
    assert await desk.state() == "applied"
    assert await desk.undo() is not None


async def test_receipts_that_could_not_be_stored_count_when_they_come_again() -> None:
    desk = await Desk.open()
    command = await desk.agree()
    batch = desk.batch(command, [desk.receipt(command, "docs", "made")])
    desk.store.fail = "before"
    with pytest.raises(OSError):
        await desk.tell(batch)
    assert (await desk.tell(batch)).verdict == "accepted"


async def test_a_transaction_that_contradicts_itself_is_never_written(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    desk = await Desk.open("docs", "search")
    await desk.say(await desk.agree(), docs="made", search="made")
    before = await _on_the_disk(desk)
    backwards = records.backwards
    monkeypatch.setattr(records, "backwards", lambda *args: backwards(*args)[::-1])
    with pytest.raises(ValidationError, match="does not go backwards"):
        await desk.undo()
    assert await _on_the_disk(desk) == before == await _in_memory(desk)


async def test_what_somebody_was_given_cannot_change_what_is_known() -> None:
    desk = await Desk.open()
    mine = await desk.transaction()
    mine.transitions.clear()
    assert (await desk.transaction()).transitions


async def test_two_presses_at_the_same_time_give_one_permission() -> None:
    desk = await Desk.open()
    answers = await asyncio.gather(*(desk.press("docs") for _ in range(5)))
    assert sum(not isinstance(answer, AuthorizationDenied) for answer in answers) == 1


# -- what need not be remembered -----------------------------------------------------


async def _turned_down(desk: Desk, name: str) -> None:
    await desk.coordinator.register_proposal(desk.propose(name, "docs"))
    await desk.coordinator.abandon(name, "no")


async def test_closed_suggestions_are_forgotten_after_their_time() -> None:
    desk = Desk(terminal_retention_days=7)
    await _turned_down(desk, "old")
    desk.wait(7 * DAY_MS)
    await _turned_down(desk, "just_in_time")
    assert set(await _on_the_disk(desk)) == {"old", "just_in_time"}
    desk.wait(1)
    await _turned_down(desk, "new")
    assert set(await _on_the_disk(desk)) == {"just_in_time", "new"}
    assert await desk.coordinator.get_transaction("old") is None


async def test_of_too_many_the_oldest_are_forgotten() -> None:
    desk = Desk(max_terminal_transactions=3)
    for number in range(8):
        desk.wait(10)
        await _turned_down(desk, f"int_{number}")
    assert set(await _on_the_disk(desk)) == {"int_5", "int_6", "int_7"}


async def test_what_can_still_be_undone_is_not_forgotten_because_a_clock_was_wrong() -> None:
    desk = await Desk.open(terminal_retention_days=1, max_terminal_transactions=1)
    await _applied(desk)
    desk.clock.jump_wall(400 * DAY_MS)
    for number in range(4):
        await _turned_down(desk, f"more_{number}")
    assert await desk.undo() is not None


async def test_an_undo_that_has_just_failed_is_not_old_because_the_clock_was_set() -> None:
    """The dates in a record never go back, so now they lie more than a year ahead."""

    desk = await Desk.open()
    await _applied(desk)
    desk.clock.jump_wall(-400 * DAY_MS)
    undo = await desk.undo()
    assert undo is not None
    assert (await desk.say(undo, docs="stuck")).state == "restore_failed"
    await desk.coordinator.close_what_is_over()
    assert await desk.undo() is not None


async def test_a_long_day_does_not_make_the_next_write_longer() -> None:
    desk = Desk()
    for number in range(40):
        desk.wait(MINUTE_MS)
        await _turned_down(desk, f"int_{number}")
    assert max(len(changed) for changed, _, _ in desk.store.commits) == 1


# -- erasing ---------------------------------------------------------------------------


async def test_what_was_erased_does_not_come_back() -> None:
    desk = await Desk.open()
    await _applied(desk)
    async with desk.coordinator.forget():
        await desk.store.commit([], ["int_1"])
    assert await desk.coordinator.get_transaction("int_1") is None
    await desk.coordinator.register_proposal(desk.propose("int_2", "docs"))
    assert set(await _on_the_disk(desk)) == {"int_2"}


async def test_nobody_writes_while_it_is_being_erased() -> None:
    desk = await Desk.open()
    async with desk.coordinator.forget():
        press = asyncio.create_task(desk.press("docs"))
        await asyncio.sleep(0.01)
        assert not press.done()
        await desk.store.commit([], ["int_1"])
    answer = await asyncio.wait_for(press, 1)
    assert isinstance(answer, AuthorizationDenied)
    assert answer.reason_code == "unknown_intervention"


async def test_if_erasing_fails_nothing_is_forgotten() -> None:
    desk = await Desk.open()
    with pytest.raises(OSError):
        async with desk.coordinator.forget():
            raise OSError("the disk is full")
    assert await desk.state() == "delivered"


async def test_a_store_that_cannot_be_read_is_read_again() -> None:
    desk = await Desk.open()
    coordinator = InterventionTransactionCoordinator(desk.ladder, store=desk.store, clock=desk.clock)
    load, attempts = desk.store.load, []

    async def once_broken() -> Any:
        attempts.append(1)
        if len(attempts) == 1:
            raise OSError("not now")
        return await load()

    desk.store.load = once_broken  # type: ignore[method-assign]
    with pytest.raises(OSError):
        await coordinator.get_transaction("int_1")
    assert await coordinator.get_transaction("int_1") is not None
    await coordinator.get_transaction("int_1")
    assert len(attempts) == 2
