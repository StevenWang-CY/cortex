"""What is taken back, what is kept, and who decides it.

A change that was agreed to, and seen, stays. The person takes it back, or the loss
of the consent it was made under does. Nothing else: no timer, no quitting and no crash.
"""

from __future__ import annotations

import pytest

from cortex.libs.schemas.intervention import SuggestedAction
from cortex.tests.unit.transaction_desk import BROWSER, EDITOR, MINUTE_MS, Desk

DAY_MS = 24 * 60 * MINUTE_MS


async def accepted(*steps: str, **options: int) -> Desk:
    desk = await Desk.open(*(steps or ("docs",)), **options)
    answer = await desk.say(await desk.agree(), **dict.fromkeys(steps or ("docs",), "made"))
    assert answer.state == "applied"
    return desk


async def go_on(desk: Desk) -> dict[str, str]:
    """The timer of the daemon. Returns what has changed, and into what."""

    return {item.intervention_id: item.stage for item in await desk.coordinator.close_what_is_over()}


# -- an accepted change stays -----------------------------------------------------


async def test_nothing_but_the_person_takes_an_accepted_change_back() -> None:
    desk = await accepted("docs", "file")
    assert await desk.coordinator.stop() == []
    await desk.coordinator.begin_again()
    assert await go_on(desk) == {}
    assert await desk.state() == "applied"
    await desk.coordinator.put_away("int_1")
    assert await desk.state() == "kept"
    assert (await desk.transaction()).restore_history == []


async def test_quitting_leaves_it_and_it_can_still_be_undone_afterwards() -> None:
    desk = await accepted("docs", "file")
    assert await desk.coordinator.stop() == []
    assert await desk.restart() == []
    assert await desk.state() == "applied"
    undo = await desk.undo()
    assert undo is not None and undo.reason == "user_undo"
    assert [back.action_id for back in undo.actions] == ["file", "docs"]


async def test_a_crash_leaves_it_too() -> None:
    desk = await accepted()
    for _ in range(3):
        assert await desk.restart() == []
    assert await desk.state() == "applied"


async def test_putting_the_card_away_keeps_the_change() -> None:
    desk = await accepted()
    await desk.coordinator.put_away("int_1")
    assert await desk.state() == "kept"
    assert await desk.undo() is None
    assert await desk.state() == "kept"


async def test_the_person_gets_all_of_it_back() -> None:
    desk = await accepted("docs", "search", "file")
    undo = await desk.undo()
    assert undo is not None and undo.reason == "user_undo"
    assert (await desk.say(undo, docs="undone", search="undone", file="undone")).state == "restored"
    assert await desk.undo() is None


async def test_undo_counts_also_for_what_is_being_taken_back_already() -> None:
    """Nobody had asked for that, so whatever is in use would have stayed. Now somebody has, and
    whoever has to do something is told so. Nothing else that was done is touched."""

    desk = await accepted("docs")
    failed = desk.propose("int_2", "docs", "file")
    await desk.show(failed)
    desk.name, desk.manifest = "int_2", failed
    unasked = (await desk.say(await desk.agree(), docs="made", file="failed")).undo
    assert unasked is not None and unasked.reason == "partial_compensation"

    undo = await desk.coordinator.undo("int_2")
    assert undo is not None and undo.reason == "user_undo"
    assert (await desk.ask(BROWSER)).undos == (undo,)
    assert (await desk.say(undo, docs="undone")).state == "restored"
    other = await desk.coordinator.get_transaction("int_1")
    assert other is not None and other.state == "applied"


async def test_advice_that_changes_nothing_is_simply_closed() -> None:
    advice = SuggestedAction(action_id="tip", action_type="start_timer", label="Set a timer")
    desk = await Desk.open(advice)
    assert desk.manifest.action_count == 0
    await desk.coordinator.put_away("int_1")
    assert await desk.state() == "abandoned"


# -- the time to undo ---------------------------------------------------------------


async def test_after_five_minutes_the_change_is_kept() -> None:
    desk = await accepted()
    until = (await desk.transaction()).open_until_unix_ms
    assert until == desk.clock.unix_ms() + 5 * MINUTE_MS
    desk.wait(5 * MINUTE_MS - 1)
    assert await go_on(desk) == {}
    desk.wait(1)
    assert await go_on(desk) == {"int_1": "kept"}
    assert await go_on(desk) == {}
    assert (await desk.transaction()).restore_history == []


async def test_the_time_is_the_persons_to_choose() -> None:
    desk = await accepted(undo_minutes=1)
    desk.wait(MINUTE_MS)
    assert await go_on(desk) == {"int_1": "kept"}


@pytest.mark.parametrize("set_to", [-600 * MINUTE_MS, -60 * MINUTE_MS, 6 * MINUTE_MS, 400 * DAY_MS])
async def test_nobody_lengthens_or_shortens_it_by_setting_the_clock(set_to: int) -> None:
    """And the card knows how long it still is, by the clock as it is set now."""

    desk = await accepted()
    desk.wait(MINUTE_MS)
    desk.clock.jump_wall(set_to)
    async with desk.coordinator.forget():
        pass  # Something old was swept out, and the rest is read again.
    assert await go_on(desk) == {}
    told = (await desk.transaction()).open_until_unix_ms
    assert told == desk.clock.unix_ms() + 4 * MINUTE_MS
    desk.wait(4 * MINUTE_MS - 1)
    assert await go_on(desk) == {}
    desk.wait(1)
    assert await go_on(desk) == {"int_1": "kept"}


async def test_an_error_after_the_clock_was_set_takes_no_time_from_anybody() -> None:
    """The write failed, so everything is read again. How old it is, is still known."""

    desk = await accepted()
    desk.clock.jump_wall(400 * DAY_MS)
    desk.store.fail = "before"
    with pytest.raises(OSError):
        await desk.undo()
    assert await go_on(desk) == {}
    assert await desk.undo() is not None


@pytest.mark.parametrize("set_to", [0, -60 * MINUTE_MS])
async def test_a_mac_that_sleeps_does_not_stop_the_time(set_to: int) -> None:
    desk = await accepted()
    desk.clock.sleep(5 * MINUTE_MS)
    desk.clock.jump_wall(set_to)
    assert await go_on(desk) == {"int_1": "kept"}


async def test_other_writes_do_not_begin_the_time_anew() -> None:
    desk = await accepted()
    for minute in range(5):
        assert await desk.state() == "applied"
        await desk.show(desk.propose(f"int_{minute + 2}", "docs"))
        desk.wait(MINUTE_MS)
    assert (await go_on(desk))["int_1"] == "kept"


async def test_the_time_goes_on_while_cortex_is_not_running() -> None:
    desk = await accepted()
    desk.wait(3 * MINUTE_MS)
    await desk.restart()
    assert await desk.state() == "applied"
    desk.wait(2 * MINUTE_MS)
    await desk.restart()
    assert await desk.state() == "kept"


async def test_it_counts_from_the_moment_in_which_all_of_it_was_seen() -> None:
    """Not from the last report. The browser may have more to say about it."""

    desk = await Desk.open()
    command = await desk.agree()
    await desk.say(command, docs="made")
    desk.wait(4 * MINUTE_MS)
    more = desk.receipt(command, "docs", "made", attempt=2)
    assert (await desk.tell(desk.batch(command, [more]))).verdict == "accepted"
    await desk.restart()
    desk.wait(MINUTE_MS)
    assert await go_on(desk) == {"int_1": "kept"}


async def test_setting_the_clock_back_during_a_restart_adds_one_whole_time_at_most() -> None:
    desk = await accepted()
    desk.clock.jump_wall(-600 * MINUTE_MS)
    await desk.restart()
    desk.wait(5 * MINUTE_MS)
    assert await go_on(desk) == {"int_1": "kept"}


async def test_an_undo_that_is_under_way_is_not_over() -> None:
    desk = await accepted()
    undo = await desk.undo()
    assert undo is not None
    desk.wait(60 * MINUTE_MS)
    assert await go_on(desk) == {}
    assert (await desk.say(undo, docs="undone")).state == "restored"


async def test_offers_nobody_took_up_are_closed_when_their_time_is_over() -> None:
    desk = await Desk.open("docs")
    desk.wait(5 * MINUTE_MS)
    assert await go_on(desk) == {"int_1": "abandoned"}


async def test_what_has_failed_is_over_and_does_not_come_back_to_the_screen() -> None:
    desk = await Desk.open("docs")
    assert (await desk.say(await desk.agree(), docs="failed")).state == "failed"
    for _ in range(7 * 24):
        desk.wait(60 * MINUTE_MS)
        assert await go_on(desk) == {}


# -- what failed as a whole is taken back -------------------------------------------


@pytest.mark.parametrize("how", ["it dies", "it quits"])
async def test_an_approval_nobody_can_see_through_any_more_is_taken_back(how: str) -> None:
    desk = await Desk.open("docs", "file")
    await desk.say(await desk.agree(), docs="made")
    [undo] = await (desk.restart() if how == "it dies" else desk.coordinator.stop())
    assert undo.reason == "partial_compensation"
    assert [back.action_id for back in undo.actions] == ["file", "docs"]
    [made, unheard] = reversed(undo.actions)
    assert made.inverse_receipt_id is not None and unheard.inverse_receipt_id is None


async def test_a_permission_that_was_never_handed_out_leaves_nothing_to_undo() -> None:
    desk = await Desk.open()
    await desk.press("docs")
    assert await desk.restart() == []
    assert await desk.state() == "failed"


async def test_offers_do_not_survive_the_process() -> None:
    desk = await Desk.open()
    assert await desk.restart() == []
    transaction = await desk.transaction()
    assert (transaction.state, transaction.transitions[-1].reason) == ("abandoned", "stopping")


async def test_putting_the_card_away_does_not_stop_what_was_agreed_to() -> None:
    desk = await Desk.open()
    command = await desk.agree()
    await desk.coordinator.put_away("int_1")
    assert await desk.state() == "applying"
    assert (await desk.say(command, docs="made")).state == "applied"


async def test_wanting_it_back_while_it_is_being_made_does_stop_it() -> None:
    desk = await Desk.open("docs", "file")
    command = await desk.agree()
    await desk.say(command, docs="made")
    undo = await desk.undo()
    assert undo is not None and undo.reason == "user_undo"
    assert [back.action_id for back in undo.actions] == ["file", "docs"]
    assert (await desk.say(undo, docs="undone", file="nothing")).state == "restored"


async def test_a_card_is_closed_before_anybody_agreed_and_not_after() -> None:
    desk = await Desk.open()
    assert await desk.coordinator.abandon("int_1", "turned down") is True
    assert await desk.state() == "abandoned"
    assert await desk.coordinator.abandon("int_1", "again") is False
    assert await desk.coordinator.abandon("int_9", "who?") is False
    busy = await Desk.open()
    await busy.agree()
    assert await busy.coordinator.abandon("int_1", "too late") is False
    assert await busy.state() == "applying"


# -- withdrawn consent ----------------------------------------------------------------


async def test_what_was_done_without_consent_any_more_is_taken_back_by_itself() -> None:
    desk = await accepted("docs", "file")
    await desk.ladder.withdraw()
    [taken] = await desk.coordinator.close_what_is_over()
    undo = taken.active_restore
    assert undo is not None and undo.reason == "system_cancelled"
    assert taken.transitions[-1].reason == "withdrawn"
    assert await go_on(desk) == {}, "once is enough"
    await desk.hand_out(undo)
    assert (await desk.say(undo, docs="undone", file="left")).state == "restored"
    assert await go_on(desk) == {}


async def test_only_what_the_consent_was_for_is_taken_back() -> None:
    desk = await accepted("docs", "search")
    other = desk.propose("int_2", "file")
    await desk.show(other)
    desk.name, desk.manifest = "int_2", other
    await desk.agree()
    await desk.ladder.withdraw("highlight_tab")
    assert await go_on(desk) == {}
    await desk.ladder.withdraw("search_error")
    [taken] = await desk.coordinator.close_what_is_over()
    assert (taken.intervention_id, taken.state) == ("int_1", "restoring")
    assert taken.active_restore is not None
    assert [back.action_id for back in taken.active_restore.actions] == ["search", "docs"]
    assert await desk.state() == "applying", "the other one goes on"


@pytest.mark.parametrize("fail", ["before", "after"])
async def test_no_error_makes_it_forget_a_withdrawal(fail: str) -> None:
    desk = await accepted()
    await desk.ladder.withdraw()
    desk.store.fail = fail
    with pytest.raises(OSError):
        await desk.coordinator.close_what_is_over()
    await go_on(desk)
    [undo] = await desk.undos()
    assert undo.reason == "system_cancelled"


async def test_a_withdrawal_is_carried_out_after_the_next_start_too() -> None:
    desk = await accepted()
    await desk.ladder.withdraw()
    [undo] = await desk.restart()
    assert undo.reason == "system_cancelled"


async def test_consent_from_another_mac_that_is_gone_counts_here_too() -> None:
    desk = await accepted()
    assert await desk.ladder.apply_remote_revocation("open_url", "a name")
    assert await go_on(desk) == {"int_1": "restoring"}


async def test_what_was_accepted_and_is_kept_stays_without_consent() -> None:
    desk = await accepted()
    desk.wait(5 * MINUTE_MS)
    assert await go_on(desk) == {"int_1": "kept"}
    await desk.ladder.withdraw()
    assert await go_on(desk) == {}
    assert await desk.state() == "kept"


async def test_consent_that_was_erased_is_no_reason_to_take_anything_back() -> None:
    desk = await accepted()
    async with desk.ladder.forget():
        pass
    assert await go_on(desk) == {}
    await desk.coordinator.put_away("int_1")
    assert await desk.state() == "kept"


@pytest.mark.parametrize("first", ["the timer", "the news"])
async def test_a_withdrawal_that_comes_after_the_time_to_undo_changes_nothing(first: str) -> None:
    """The lid was closed two minutes after somebody had agreed, and is opened three hours
    later. Meanwhile consent was withdrawn on another Mac. Whoever is quicker after waking,
    the page has stood for three hours, and stays."""

    desk = await accepted()
    desk.wait(2 * MINUTE_MS)
    desk.clock.sleep(178 * MINUTE_MS)
    if first == "the timer":
        assert await go_on(desk) == {"int_1": "kept"}
    await desk.ladder.apply_remote_revocation("open_url", "a name")
    await go_on(desk)
    assert await desk.state() == "kept"


@pytest.mark.parametrize("then", ["sleeps", "restarts", "withdraws again"])
async def test_a_withdrawal_in_time_counts_whenever_somebody_looks(then: str) -> None:
    desk = await accepted()
    desk.wait(5 * MINUTE_MS - 1)
    await desk.ladder.withdraw("open_url")
    desk.clock.sleep(60 * MINUTE_MS)
    if then == "withdraws again":
        await desk.ladder.withdraw()
    if then == "restarts":
        desk.ladder = desk.next_ladder()
        [undo] = await desk.restart()
        assert undo.reason == "system_cancelled"
    else:
        assert await go_on(desk) == {"int_1": "restoring"}


async def test_an_offer_that_is_switched_off_leaves_the_screen() -> None:
    """Nobody can agree to it any more, not even to the rest of it."""

    desk = await Desk.open("docs", "file")
    await desk.ladder.switch("search_error", on=False)
    assert await go_on(desk) == {}
    await desk.ladder.switch("open_url", on=False)
    assert await go_on(desk) == {"int_1": "abandoned"}
    assert (await desk.transaction()).transitions[-1].reason == "withdrawn"


async def test_what_was_agreed_to_after_the_withdrawal_stays() -> None:
    desk = await Desk.open()
    await desk.ladder.withdraw()
    assert await go_on(desk) == {}, "whoever agrees now consents anew"
    await desk.say(await desk.agree(), docs="made")
    assert await go_on(desk) == {}
    assert await desk.state() == "applied"


@pytest.mark.parametrize("who", ["the person", "the consent"])
async def test_what_changed_nothing_is_over_as_soon_as_it_is_to_be_taken_back(who: str) -> None:
    """The page was open already. Nobody is asked to close it, and nobody looks at it again."""

    desk = await Desk.open()
    await desk.say(await desk.agree(), docs="already")
    if who == "the person":
        assert await desk.undo() is None
    else:
        await desk.ladder.withdraw()
        assert await go_on(desk) == {"int_1": "kept"}
    assert await desk.state() == "kept"
    assert await go_on(desk) == {}


async def test_the_person_is_heard_while_a_withdrawal_is_carried_out() -> None:
    desk = await accepted()
    await desk.ladder.withdraw()
    undo = await desk.undo()
    assert undo is not None and undo.reason == "user_undo", "they have asked for it"


# -- an undo that is under way ----------------------------------------------------------


async def test_asking_again_while_it_runs_is_a_new_undo_and_one_answer_is_enough() -> None:
    """The person's word holds for some minutes only, so every press has a time of its own.
    The browser is asked at once, whatever it was told before, and may answer either."""

    for answered in (0, 1):
        desk = await accepted("docs", "search")
        undos = [await desk.undo(), await desk.undo()]
        assert undos[0] is not None and undos[1] is not None
        assert undos[0].restore_id != undos[1].restore_id
        assert (await desk.coordinator.what_to_say(BROWSER[1], just_connected=True)).undos == (undos[1],)
        assert (await desk.say(undos[answered], docs="undone", search="undone")).state == "restored"


async def test_asking_again_changes_nothing_if_nothing_is_left_by_then() -> None:
    """Nobody had heard from the browser, so it was asked to take the page back. Then its first
    report arrives after all: there never was a page. It still has to answer the undo."""

    desk = await Desk.open()
    command = await desk.agree()
    undo = await desk.coordinator.give_up(command.authorization.authorization_id)
    assert undo is not None
    assert (await desk.say(command, docs="failed")).state == "restoring"
    assert await desk.undo() == undo
    assert (await desk.say(undo, docs="nothing")).state == "restored"


async def test_trying_again_is_a_new_undo_and_ends_like_any_other() -> None:
    """A program that finds the same obstacle repeats its last word with the same number.
    Under the old name that would be no news, and the card would wait for ever."""

    desk = await accepted("docs", "search")
    first = await desk.undo()
    assert first is not None
    assert (await desk.say(first, docs="stuck", search="undone")).state == "restore_failed"
    names = {first.restore_id}
    for _ in range(3):
        again = await desk.undo()
        assert again is not None and again.restore_id not in names
        names.add(again.restore_id)
        assert [back.action_id for back in again.actions] == ["docs"], "the search is gone"
        assert await desk.state() == "restoring"
        assert (await desk.say(again, docs="stuck")).state == "restore_failed"
    last = await desk.undo()
    assert last is not None
    assert (await desk.say(last, docs="undone")).state == "restored"


async def test_a_report_about_something_else_does_not_end_the_second_try() -> None:
    desk = await Desk.open("docs", "search")
    command = await desk.agree()
    await desk.say(command, docs="made", search="made")
    first = await desk.undo()
    assert first is not None
    await desk.say(first, docs="stuck", search="stuck")
    again = await desk.undo()
    assert again is not None
    late = desk.receipt(command, "docs", "made", attempt=9)
    assert (await desk.tell(desk.batch(command, [late]))).state == "restoring"
    repeated = desk.batch(first, [desk.receipt(first, "docs", "stuck", attempt=10)])
    assert (await desk.tell(repeated)).state == "restoring", "that was the first try"
    assert (await desk.say(again, docs="undone", search="stuck")).state == "restore_failed"


async def test_an_undo_nobody_asked_for_becomes_the_persons_when_they_try_again() -> None:
    """What nobody asked back may be left with the person. What they ask back is not."""

    desk = await Desk.open("docs", "file")
    answer = await desk.say(await desk.agree(), docs="made", file="failed")
    assert answer.undo is not None and answer.undo.reason == "partial_compensation"
    await desk.hand_out(answer.undo)
    await desk.say(answer.undo, docs="stuck")
    asked = await desk.undo()
    assert asked is not None and asked.reason == "user_undo"
    assert (await desk.say(asked, docs="undone")).state == "restored"


@pytest.mark.parametrize("last", ["the first undo", "the second undo"])
async def test_a_late_answer_to_the_first_undo_counts_for_the_second(last: str) -> None:
    desk = await accepted("docs", "file")
    first = await desk.undo()
    assert first is not None
    await desk.say(first, docs="stuck", file="stuck")
    second = await desk.undo()
    assert second is not None and second.restore_id != first.restore_id
    # The browser never gets the second one. What it says about the first is enough.
    answers = [(first, {"docs": "undone"}), (second, {"file": "undone"})]
    for undo, said in answers if last == "the second undo" else reversed(answers):
        assert await desk.state() == "restoring"
        await desk.say(undo, **said)
    assert await desk.state() == "restored"
    assert await desk.undos() == []


async def test_an_undo_survives_the_process() -> None:
    desk = await accepted()
    undo = await desk.undo()
    assert await desk.restart() == [undo]
    assert undo is not None
    assert (await desk.say(undo, docs="undone")).state == "restored"


async def test_what_is_forgotten_at_the_start_is_not_asked_back() -> None:
    desk = await accepted()
    undo = await desk.undo()
    assert undo is not None
    await desk.say(undo, docs="stuck")
    desk.wait(8 * DAY_MS)
    assert await desk.restart() == []
    assert await desk.coordinator.get_transaction("int_1") is None
    assert (await desk.ask(BROWSER)).undos == ()


# -- what the person has taken over -------------------------------------------------------


async def test_what_was_left_alone_is_known() -> None:
    desk = await accepted("docs", "search", "file")
    undo = await desk.undo()
    assert undo is not None
    answer = await desk.say(undo, docs="left", search="gone", file="undone")
    assert answer.state == "restored"
    receipts = (await desk.transaction()).receipts
    said = {r.action_id: r.disposition for r in receipts if r.takes_back}
    assert said == {"docs": "left", "search": "gone", "file": "undone"}


async def test_nothing_is_known_about_a_suggestion_nobody_knows() -> None:
    desk = await Desk.open()
    assert await desk.coordinator.undo("int_9") is None
    await desk.coordinator.put_away("int_9")
    assert await desk.coordinator.get_transaction("int_9") is None
    assert (await desk.ask(EDITOR)).undos == ()
