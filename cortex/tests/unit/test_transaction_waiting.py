"""Whoever was away hears it when they come back, and nobody is waited for for ever."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from cortex.services.intervention_engine.reminders import Reminders
from cortex.services.intervention_engine.transaction import ToSay
from cortex.tests.unit.transaction_desk import BROWSER, EDITOR, MINUTE_MS, Desk

SECOND_MS = 1_000
DAY_MS = 86_400_000


async def accepted(*steps: str) -> Desk:
    desk = await Desk.open(*steps)
    await desk.say(await desk.agree(), **{step.action_id: "made" for step in desk.steps})
    return desk


async def asked_back(*steps: str) -> tuple[Desk, Any]:
    """The undo is on its way to everybody."""

    desk = await accepted(*steps)
    undo = await desk.undo()
    assert undo is not None
    return desk, undo


async def asked_for(desk: Desk, by: tuple[str, str], **how: bool) -> list[list[str]]:
    """The steps this program is told to take back now, of each undo."""

    return [[back.action_id for back in undo.actions] for undo in (await desk.ask(by, **how)).undos]


async def heard(desk: Desk, seconds: int, *, by: tuple[str, str] = BROWSER) -> list[int]:
    """At which seconds from now this program is told to take something back."""

    said = []
    for second in range(0, seconds, 5):
        if (await desk.ask(by)).undos:
            said.append(second)
        desk.wait(5 * SECOND_MS)
    return said


# -- saying it again ----------------------------------------------------------------------


async def test_an_undo_is_said_again_until_it_is_confirmed() -> None:
    """The browser had it, and could not write it down. Its connection never broke."""

    desk, undo = await asked_back()
    assert await heard(desk, 600) == [30, 90, 210, 450]
    await desk.say(undo, docs="undone")
    assert await heard(desk, 3_600) == []


async def test_an_undo_that_did_not_work_is_said_again_for_two_minutes_and_then_no_more() -> None:
    """What stands there later is the person's, and they may have begun to use it."""

    desk, undo = await asked_back()
    await desk.say(undo, docs="stuck")
    assert await heard(desk, 86_400) == [30, 90]
    assert await desk.state() == "restore_failed"
    assert (await desk.ask(BROWSER, just_connected=True)).undos == ()

    again = await desk.undo()
    assert again is not None, "the person has asked once more"
    await desk.say(again, docs="stuck")
    assert await heard(desk, 600) == [30, 90]


async def test_a_passing_obstacle_is_overcome_without_another_press() -> None:
    desk, undo = await asked_back()
    await desk.say(undo, docs="stuck")
    desk.wait(30 * SECOND_MS)
    [said] = (await desk.ask(BROWSER)).undos
    assert said == undo
    assert await desk.state() == "restore_failed", "nobody has asked for another try"
    assert (await desk.say(said, docs="undone")).state == "restored"


async def test_the_two_minutes_end_with_the_process_and_do_not_begin_anew() -> None:
    desk, undo = await asked_back()
    await desk.say(undo, docs="stuck")
    await desk.restart()
    assert (await desk.ask(BROWSER, just_connected=True)).undos == ()


async def test_whoever_has_answered_a_part_of_it_is_still_asked_for_the_rest() -> None:
    """And for the part that did not work only for two minutes, like anybody else."""

    desk, undo = await asked_back("docs", "search")
    await desk.say(undo, docs="stuck")
    desk.wait(30 * SECOND_MS)
    assert await asked_for(desk, BROWSER) == [["search", "docs"]]
    desk.wait(60 * MINUTE_MS)
    assert await asked_for(desk, BROWSER) == [["search"]]
    await desk.say(undo, search="undone")
    desk.wait(60 * MINUTE_MS)
    assert await asked_for(desk, BROWSER) == []


async def test_whoever_connects_hears_all_of_it_at_once() -> None:
    desk, _ = await asked_back("docs", "file")
    assert await asked_for(desk, EDITOR) == []
    assert await asked_for(desk, EDITOR, just_connected=True) == [["file"]]
    assert await asked_for(desk, EDITOR) == []
    desk.wait(30 * SECOND_MS)
    assert await asked_for(desk, EDITOR) == [["file"]], "the pauses begin anew as well"


async def test_every_window_is_asked_for_its_own_part_only() -> None:
    desk, undo = await asked_back("docs", "file")
    assert await asked_for(desk, ("vscode", "editor_2"), just_connected=True) == []
    await desk.say(undo, file="undone")
    assert await asked_for(desk, EDITOR, just_connected=True) == []
    [asked] = (await desk.ask(BROWSER, just_connected=True)).undos
    assert (asked.restore_id, len(asked.actions)) == (undo.restore_id, 1)


async def test_whoever_was_away_can_answer_all_the_same() -> None:
    """Nobody handed it out to the editor when the person asked, because it was not there."""

    desk = await accepted("docs", "file")
    undo = await desk.coordinator.undo("int_1")
    assert undo is not None
    await desk.coordinator.bind_dispatch_targets(undo.restore_id, {"docs": BROWSER[1]})
    assert (await desk.say(undo, docs="undone")).state == "restoring"
    [asked] = (await desk.ask(EDITOR, just_connected=True)).undos
    assert (await desk.say(asked, file="undone")).state == "restored"


async def test_after_a_night_it_is_said_once() -> None:
    desk, undo = await asked_back()
    desk.clock.sleep(8 * 60 * MINUTE_MS)
    assert [(await desk.ask(BROWSER)).undos for _ in range(3)] == [(undo,), (), ()]


async def test_what_is_kept_is_said_once_for_each_connection() -> None:
    desk = await accepted("docs")
    assert (await desk.ask(BROWSER, just_connected=True)).kept == ()
    desk.wait(5 * MINUTE_MS)
    await desk.coordinator.close_what_is_over()
    [kept] = (await desk.ask(BROWSER)).kept
    assert (kept.intervention_id, kept.state) == ("int_1", "kept")
    desk.wait(DAY_MS)
    assert (await desk.ask(BROWSER)).kept == ()
    assert len((await desk.ask(BROWSER, just_connected=True)).kept) == 1
    assert (await desk.ask(EDITOR, just_connected=True)).kept == ()


async def test_nothing_is_said_about_what_was_erased() -> None:
    desk, _ = await asked_back()
    desk.wait(30 * SECOND_MS)
    async with desk.coordinator.forget():
        await desk.store.commit([], ["int_1"])
    assert await desk.ask(BROWSER) == ToSay()


async def test_nobody_hears_everything_anew_because_something_old_was_swept_out() -> None:
    desk, undo = await asked_back()
    assert await heard(desk, 100) == [30, 90]
    async with desk.coordinator.forget():
        pass
    assert await heard(desk, 120) == [110]


def test_what_nobody_waits_for_any_more_is_not_remembered() -> None:
    """A daemon runs for months. If the name came again, it would be news again."""

    reminders = Reminders(Desk().clock)
    for undos, news in ((["undo"], []), ([], ["kept"])):
        assert reminders.due("browser_1", undos=undos, news=news) == {*undos, *news}
        assert reminders.due("browser_1", undos=undos, news=news) == set()
        assert reminders.due("browser_1", undos=[], news=[]) == set()
        assert reminders.due("browser_1", undos=undos, news=news) == {*undos, *news}


# -- every state has an end -----------------------------------------------------------------


async def test_an_approval_nobody_has_answered_in_time_is_taken_back() -> None:
    desk = await Desk.open("docs", "file")
    await desk.say(await desk.agree(), docs="made")
    desk.wait(40 * SECOND_MS - 1)
    assert await desk.coordinator.close_what_is_over() == []
    desk.wait(1)
    [given_up] = await desk.coordinator.close_what_is_over()
    assert given_up.state == "restoring"
    assert await asked_for(desk, EDITOR) == [["file"]]
    assert await asked_for(desk, BROWSER) == [["docs"]]


async def test_whoever_has_changed_nothing_is_not_asked_to_take_it_back() -> None:
    """The browser has said that it did not work. If it is closed now, nobody waits for it."""

    desk = await Desk.open("docs", "search", "file")
    await desk.say(await desk.agree(), docs="failed", search="already")
    desk.wait(MINUTE_MS)
    [given_up] = await desk.coordinator.close_what_is_over()
    assert given_up.active_restore is not None
    assert [back.action_id for back in given_up.active_restore.actions] == ["file"]


async def test_after_a_week_nobody_is_waited_for() -> None:
    desk, _ = await asked_back()
    desk.wait(7 * DAY_MS - 1)
    assert await desk.coordinator.close_what_is_over() == []
    desk.wait(1)
    [given_up] = await desk.coordinator.close_what_is_over()
    assert given_up.state == "restore_failed"
    assert await desk.coordinator.close_what_is_over() == []


@pytest.mark.parametrize("ahead", [-400, 0, 400])
@pytest.mark.parametrize("set_to", [-400, -8, 8, 29, 400])
async def test_setting_the_clock_changes_nothing_about_an_undo(ahead: int, set_to: int) -> None:
    """The clock may have been wrong when it was asked for, or is set right after that."""

    desk = await accepted()
    desk.clock.jump_wall(ahead * DAY_MS)
    undo = await desk.undo()
    assert undo is not None
    desk.wait(SECOND_MS)
    desk.clock.jump_wall(set_to * DAY_MS)
    assert await desk.coordinator.close_what_is_over() == []
    assert (await desk.ask(BROWSER, just_connected=True)).undos == (undo,)
    desk.wait(7 * DAY_MS)
    [given_up] = await desk.coordinator.close_what_is_over()
    assert given_up.state == "restore_failed"
    for _ in range(28):
        desk.wait(DAY_MS)
        await desk.coordinator.close_what_is_over()
    assert (await desk.store.load()).transactions == {}, "it is asked about no longer than any other"


async def test_after_a_start_an_undo_from_the_future_counts_as_an_old_one() -> None:
    """Only the wall clock can tell, and it was wrong. Else every start would begin anew."""

    desk = await accepted()
    desk.clock.jump_wall(400 * DAY_MS)
    assert await desk.undo() is not None
    desk.clock.jump_wall(-400 * DAY_MS)
    assert await desk.restart() == []
    assert await desk.coordinator.get_transaction("int_1") is None


async def test_who_comes_back_later_is_still_heard() -> None:
    desk, undo = await asked_back()
    desk.wait(8 * DAY_MS)
    await desk.coordinator.close_what_is_over()
    assert (await desk.ask(BROWSER, just_connected=True)).undos == (undo,)
    assert (await desk.say(undo, docs="undone")).state == "restored"


async def test_trying_again_is_worth_another_week_but_not_for_ever() -> None:
    desk, _ = await asked_back()
    days, tries = 0, 1
    while days < 60:
        desk.wait(DAY_MS)
        days += 1
        changed = await desk.coordinator.close_what_is_over()
        if await desk.coordinator.get_transaction("int_1") is None:
            assert changed == [], "nobody is told of what is not known any more"
            break
        if await desk.state() == "restore_failed":
            assert await desk.undo() is not None
            tries += 1
    assert (days, tries) == (29, 5)


async def test_nobody_is_told_of_what_is_forgotten_in_the_same_moment() -> None:
    """The Mac was closed, so the end of the wait and the end of the story are seen at once."""

    desk, _ = await asked_back()
    desk.wait(7 * DAY_MS)
    await desk.coordinator.close_what_is_over()
    desk.wait(DAY_MS)
    assert await desk.undo() is not None
    desk.clock.sleep(21 * DAY_MS)
    assert await desk.coordinator.close_what_is_over() == []
    assert (await desk.store.load()).transactions == {}


async def test_an_answer_that_comes_after_all_of_that_is_the_last_word() -> None:
    """The Mac was closed for a month. The answer is there before the desk has looked."""

    desk, undo = await asked_back()
    desk.clock.sleep(28 * DAY_MS + 1)
    answer = await desk.say(undo, docs="stuck")
    assert (answer.verdict, answer.state, answer.undo, answer.over) == ("unknown", None, None, True)
    assert answer.why
    assert (await desk.store.load()).transactions == {}
    again = await desk.say(undo, docs="stuck")
    assert (again.verdict, again.state) == ("unknown", None), "and it is so from then on"
    assert await desk.coordinator.get_transaction("int_1") is None


async def test_a_mac_that_starts_every_day_does_not_begin_to_wait_anew() -> None:
    desk, undo = await asked_back()
    for _ in range(7):
        assert await desk.restart() == [undo]
        desk.wait(DAY_MS)
    assert await desk.restart() == []
    assert await desk.state() == "restore_failed"


async def _shown(desk: Desk) -> None:
    return None


async def _under_way(desk: Desk) -> None:
    await desk.agree()


async def _permitted(desk: Desk) -> None:
    await desk.press(*(step.action_id for step in desk.steps))


async def _made(desk: Desk) -> None:
    await desk.say(await desk.agree(), docs="made", file="made")


async def _made_in_part(desk: Desk) -> None:
    await desk.say(await desk.agree(), docs="made", file="failed")


async def _failed(desk: Desk) -> None:
    await desk.say(await desk.agree(), docs="failed", file="failed")


async def _asked_back(desk: Desk) -> None:
    await _made(desk)
    await desk.undo()


async def _stuck(desk: Desk) -> None:
    await _made(desk)
    undo = await desk.undo()
    assert undo is not None
    await desk.say(undo, docs="stuck", file="undone")


async def _withdrawn(desk: Desk) -> None:
    await _made(desk)
    await desk.ladder.withdraw()


async def _runs(desk: Desk) -> None:
    """The process lives on."""


async def _restarts(desk: Desk) -> None:
    await desk.restart()


async def _restarts_badly(desk: Desk) -> None:
    """The first write after the start fails, and the process goes on all the same."""

    desk.store.fail = "before"
    try:
        await desk.restart()
    except OSError:
        return
    desk.store.fail = None  # There was nothing to write.


@pytest.mark.parametrize("every_day", [_runs, _restarts, _restarts_badly])
@pytest.mark.parametrize(
    "then",
    [
        _shown, _permitted, _under_way, _made, _made_in_part, _failed, _asked_back, _stuck,
        _withdrawn,
    ],
)
async def test_whatever_happens_it_is_over_one_day(
    then: Callable[[Desk], Awaitable[None]], every_day: Callable[[Desk], Awaitable[None]]
) -> None:
    """Nobody ever answers again. What does not wait for anybody has ended at the first
    look, and three weeks later nothing is left of the rest either."""

    desk = await Desk.open("docs", "file")
    await then(desk)
    for day in range(21):
        desk.wait(DAY_MS)
        await every_day(desk)
        await desk.coordinator.close_what_is_over()
        known = await desk.coordinator.get_transaction("int_1")
        ended = {"abandoned", "failed", "kept", "restoring", "restore_failed"}
        assert known is None or known.state in ended, (day, known.state)
    assert (await desk.store.load()).transactions == {}


async def test_the_first_look_after_a_bad_start_does_what_the_start_should_have_done() -> None:
    desk = await Desk.open("docs", "file")
    await desk.agree()
    desk.store.fail = "before"
    with pytest.raises(OSError):
        await desk.restart()
    [given_up] = await desk.coordinator.close_what_is_over()
    assert given_up.state == "restoring"
    assert await asked_for(desk, EDITOR, just_connected=True) == [["file"]]
