"""What programs report, and what the coordinator makes of it.

Whatever a client can send gets an answer, and after that it need not send it
again. All of a batch counts, or nothing of it.
"""

from __future__ import annotations

import json
import random
from itertools import permutations
from typing import Any

import pytest

from cortex.tests.unit.transaction_desk import BROWSER, EDITOR, Desk

ALL = ("docs", "search", "file")


# -- an approval counts as a whole ----------------------------------------------


async def test_it_is_applied_once_everybody_has_said_so() -> None:
    desk = await Desk.open("docs", "file")
    command = await desk.agree()
    first = await desk.say(command, docs="made")
    assert (first.verdict, first.state, first.undo) == ("accepted", "applying", None)
    second = await desk.say(command, file="made")
    assert (second.verdict, second.state, second.undo) == ("accepted", "applied", None)


@pytest.mark.parametrize("failure", ["failed", "unsure"])
async def test_if_one_program_fails_the_other_takes_its_step_back(failure: str) -> None:
    desk = await Desk.open("docs", "file")
    command = await desk.agree()
    answer = await desk.say(command, docs="made", file=failure)
    assert answer.state == "restoring" and answer.undo is not None
    assert answer.undo.reason == "partial_compensation"
    asked = {back.action_id: back.owner_client_instance_id for back in answer.undo.actions}
    expected = {"docs": BROWSER[1], "file": EDITOR[1]} if failure == "unsure" else {"docs": BROWSER[1]}
    assert asked == expected
    await desk.hand_out(answer.undo)
    last = await desk.say(answer.undo, **dict.fromkeys(asked, "undone"))
    assert last.state == "restored"


async def test_steps_are_taken_back_in_the_opposite_order() -> None:
    desk = await Desk.open(*ALL)
    answer = await desk.say(await desk.agree(), docs="made", search="made", file="unsure")
    assert answer.undo is not None
    assert [back.action_id for back in answer.undo.actions] == ["file", "search", "docs"]


async def test_the_undo_names_the_report_it_rests_on() -> None:
    desk = await Desk.open("docs")
    command = await desk.agree()
    note = {"cortexEffectMayExist": True, "tab": 44}
    receipt = desk.receipt(command, "docs", "unsure", inverse_payload_json=json.dumps(note, separators=(",", ":")))
    answer = await desk.tell(desk.batch(command, [receipt]))
    assert answer.undo is not None
    [back] = answer.undo.actions
    assert back.inverse_receipt_id == receipt.receipt_id
    assert back.inverse_payload_json == receipt.inverse_payload_json
    assert back.original_authorization_id == command.authorization.authorization_id


async def test_nothing_is_taken_back_if_nothing_was_changed() -> None:
    desk = await Desk.open("docs", "search")
    answer = await desk.say(await desk.agree(), docs="already", search="failed")
    assert (answer.state, answer.undo, answer.over) == ("failed", None, True)


async def test_if_the_command_reached_nobody_nothing_was_done() -> None:
    desk = await Desk.open("docs", "search")
    name = (await desk.press("docs", "search")).authorization.authorization_id
    assert await desk.coordinator.give_up(name) is None
    assert await desk.state() == "failed"
    assert await desk.coordinator.give_up(name) is None, "said twice, it changes nothing"


async def test_whoever_was_handed_a_step_is_asked_to_take_it_back() -> None:
    """It did not reach everybody, or not everybody has answered in time."""

    desk = await Desk.open("docs", "file")
    name = (await desk.agree()).authorization.authorization_id
    undo = await desk.coordinator.give_up(name)
    assert undo is not None and undo.reason == "partial_compensation"
    assert {back.action_id for back in undo.actions} == {"docs", "file"}
    assert await desk.coordinator.give_up(name) == undo
    assert (await desk.say(undo, docs="undone", file="nothing")).state == "restored"
    assert await desk.coordinator.give_up(name) is None


async def test_what_was_accepted_is_not_given_up() -> None:
    desk = await Desk.open()
    command = await desk.agree()
    await desk.say(command, docs="made")
    assert await desk.coordinator.give_up(command.authorization.authorization_id) is None
    assert await desk.state() == "applied"


# -- late, twice, and in any order -----------------------------------------------


async def test_a_receipt_that_comes_again_changes_nothing() -> None:
    desk = await Desk.open()
    command = await desk.agree()
    batch = desk.batch(command, [desk.receipt(command, "docs", "made")])
    first = await desk.tell(batch)
    before, written = await desk.transaction(), len(desk.store.commits)
    again = await desk.tell(batch)
    assert (first.verdict, again.verdict, again.state) == ("accepted", "seen", "applied")
    assert await desk.transaction() == before
    assert len(desk.store.commits) == written


async def test_the_first_word_with_a_number_stands() -> None:
    desk = await Desk.open()
    command = await desk.agree()
    await desk.tell(desk.batch(command, [desk.receipt(command, "docs", "made", attempt=1)]))
    other = desk.receipt(command, "docs", "failed", attempt=1, receipt_id="rcpt_other")
    answer = await desk.tell(desk.batch(command, [other]))
    assert (answer.verdict, answer.state) == ("seen", "applied")
    [kept] = (await desk.transaction()).receipts
    assert kept.status == "succeeded"


async def test_the_later_word_counts_whichever_arrives_first() -> None:
    desk = await Desk.open("docs", "search")
    command = await desk.agree()
    older = desk.receipt(command, "docs", "unsure", attempt=1)
    newer = desk.receipt(command, "docs", "made", attempt=2)
    await desk.tell(desk.batch(command, [newer]))
    await desk.tell(desk.batch(command, [older]))
    answer = await desk.say(command, search="made")
    assert (answer.state, answer.undo) == ("applied", None)


async def test_a_proven_undo_outweighs_a_late_report_that_it_was_made() -> None:
    desk = await Desk.open()
    command = await desk.agree()
    made = desk.batch(command, [desk.receipt(command, "docs", "made")])
    undo = await desk.undo()
    assert undo is not None
    assert (await desk.say(undo, docs="undone")).state == "restored"
    late = await desk.tell(made)
    assert (late.verdict, late.state, late.undo, late.over) == ("accepted", "restored", None, True)


async def test_a_report_during_the_undo_does_not_turn_it_around() -> None:
    desk = await Desk.open()
    command = await desk.agree()
    made = desk.batch(command, [desk.receipt(command, "docs", "made")])
    undo = await desk.undo()
    assert undo is not None
    late = await desk.tell(made)
    assert (late.state, late.undo) == ("restoring", None)
    assert (await desk.say(undo, docs="undone")).state == "restored"


async def test_an_undo_that_failed_may_still_succeed() -> None:
    desk = await Desk.open("docs", "search")
    await desk.say(await desk.agree(), docs="made", search="made")
    undo = await desk.undo()
    assert undo is not None
    assert (await desk.say(undo, docs="stuck", search="undone")).state == "restore_failed"
    good_news = await desk.say(undo, docs="undone")
    assert (good_news.verdict, good_news.state) == ("accepted", "restored")


@pytest.mark.parametrize("ended", ["restoring", "restore_failed", "failed", "restored", "kept"])
async def test_what_was_made_although_the_approval_had_ended_is_taken_back(ended: str) -> None:
    """The person was told that it is over, so nothing may be left. Only what is kept stays.

    No real program says that a step was made after it has said that it was not. So the
    late report has to be made up.
    """

    desk = await Desk.open("docs", "search")
    command = await desk.agree()
    first = {"docs": "made", "search": "already"}
    await desk.say(command, **(dict.fromkeys(first, "failed") if ended == "failed" else first))
    if ended == "kept":
        await desk.coordinator.put_away("int_1")
    elif ended != "failed":
        undo = await desk.undo()
        assert undo is not None and [back.action_id for back in undo.actions] == ["docs"]
        if ended != "restoring":
            await desk.say(undo, docs="undone" if ended == "restored" else "stuck")
    assert await desk.state() == ended

    late = desk.receipt(command, "search", "made", attempt=2)
    answer = await desk.tell(desk.batch(command, [late]))
    assert answer.verdict == "accepted"
    if ended == "kept":
        assert (answer.state, answer.undo) == ("kept", None)
        return
    assert answer.state == "restoring" and answer.undo is not None
    still = ["search", "docs"] if ended in ("restoring", "restore_failed") else ["search"]
    assert [back.action_id for back in answer.undo.actions] == still
    assert (await desk.say(answer.undo, **dict.fromkeys(still, "undone"))).state == "restored"


async def test_the_order_of_arrival_never_changes_the_outcome() -> None:
    ends = set()
    for order in permutations(range(3)):
        desk = await Desk.open(*ALL)
        command = await desk.agree()
        words = [("docs", "made"), ("search", "made"), ("file", "failed")]
        answer: Any = None
        for place in order:
            answer = await desk.say(command, **dict([words[place]]))
        assert answer.undo is not None
        ends.add(tuple(back.action_id for back in answer.undo.actions))
    assert ends == {("search", "docs")}


# -- every batch gets an answer ---------------------------------------------------


async def test_receipts_about_something_nobody_knows_can_be_dropped() -> None:
    desk = await Desk.open()
    command = await desk.agree()
    batch = desk.batch(command, [desk.receipt(command, "docs", "made")])
    desk.store = type(desk.store)()
    desk.coordinator = desk._coordinator()
    answer = await desk.tell(batch)
    assert (answer.verdict, answer.state, answer.over) == ("unknown", None, True)


WRONG: dict[str, dict[str, Any]] = {
    "another command": {"authorization_id": "authz_made_up"},
    "another manifest": {"manifest_sha256": "0" * 64},
    "a step that does not exist": {"action_id": "coffee"},
    "an undo nobody asked for": {"phase": "restore"},
    "nobody looked": {"verification": "not_applicable"},
    "nothing to undo it with": {"inverse_payload_json": None},
    "it does not say what was seen": {"after_fingerprint": None},
}


@pytest.mark.parametrize("wrong", WRONG)
async def test_receipts_that_answer_nothing_are_answered_and_leave_nothing_behind(wrong: str) -> None:
    desk = await Desk.open()
    command = await desk.agree()
    before, written = await desk.transaction(), len(desk.store.commits)
    changes = dict(WRONG[wrong])
    batch_changes = {k: v for k, v in changes.items() if k in ("authorization_id", "manifest_sha256")}
    name = changes.get("authorization_id", command.authorization.authorization_id)
    step, phase = changes.get("action_id", "docs"), changes.get("phase", "apply")
    receipt = desk.receipt(
        command, step, "made", idempotency_key=f"{name}:{step}:{phase}:1", **changes
    )
    answer = await desk.tell(desk.batch(command, [receipt], **batch_changes))
    assert (answer.verdict, answer.state, answer.over) == ("unknown", "applying", False)
    assert answer.why
    assert await desk.transaction() == before
    assert len(desk.store.commits) == written
    assert (await desk.say(command, docs="made")).state == "applied"


@pytest.mark.parametrize("by", [("chrome", "browser_2"), ("vscode", BROWSER[1]), ("toaster", BROWSER[1]), EDITOR])
async def test_only_whoever_was_handed_a_step_can_report_it(by: tuple[str, str]) -> None:
    desk = await Desk.open()
    command = await desk.agree()
    answer = await desk.tell(desk.batch(command, [desk.receipt(command, "docs", "made")]), by)
    assert (answer.verdict, answer.state) == ("unknown", "applying")
    await desk.say(command, docs="made")
    undo = await desk.undo()
    assert undo is not None
    answer = await desk.tell(desk.batch(undo, [desk.receipt(undo, "docs", "undone")]), by)
    assert (answer.verdict, answer.state) == ("unknown", "restoring")


async def test_a_receipt_before_the_steps_were_handed_out_answers_nothing() -> None:
    desk = await Desk.open()
    command = await desk.press("docs")
    assert (await desk.say(command, docs="made")).verdict == "unknown"


async def test_who_sent_a_receipt_is_not_for_the_receipt_to_say() -> None:
    desk = await Desk.open()
    command = await desk.agree()
    boast = desk.receipt(
        command, "docs", "made", source_client_type="daemon", source_client_id="somebody"
    )
    await desk.tell(desk.batch(command, [boast]))
    [kept] = (await desk.transaction()).receipts
    assert (kept.source_client_type, kept.source_client_id) == BROWSER


async def test_one_bad_receipt_spoils_the_batch() -> None:
    desk = await Desk.open("docs", "search")
    command = await desk.agree()
    good = desk.receipt(command, "docs", "made")
    bad = desk.receipt(command, "search", "made", after_fingerprint=None)
    before = await desk.transaction()
    assert (await desk.tell(desk.batch(command, [good, bad]))).verdict == "unknown"
    assert await desk.transaction() == before


async def test_a_receipt_of_another_suggestion_is_not_taken_twice() -> None:
    desk = await Desk.open()
    command = await desk.agree()
    receipt = desk.receipt(command, "docs", "made")
    await desk.tell(desk.batch(command, [receipt]))
    desk.name, desk.manifest = "int_2", desk.propose("int_2", "docs")
    await desk.show(desk.manifest)
    second = await desk.agree()
    stolen = desk.receipt(second, "docs", "made", receipt_id=receipt.receipt_id)
    answer = await desk.tell(desk.batch(second, [stolen]))
    assert (answer.verdict, answer.state) == ("unknown", "applying")


async def test_no_batch_a_client_can_send_raises() -> None:
    """Take true receipts, bend them in every field, and send them to a busy desk."""

    verdicts, states = set(), set()
    fields = {
        "receipt_id": ["rcpt_x", "rcpt_y"], "action_id": [*ALL, "x"], "attempt": [1, 2, 100],
        "phase": ["apply", "compensate", "restore"], "source_client_id": [None, "x"],
        "verification": ["verified", "not_applicable"], "after_fingerprint": [None, "0" * 64],
        "inverse_payload_json": [None, "{}", '{"noEffect":true}', '{"noEffect":1}'],
        "disposition": [None, "left", "undone"],
    }
    for seed in range(12):
        chance = random.Random(seed)
        desk = await Desk.open(*ALL)
        first = await desk.agree()
        answer = await desk.say(first, docs="made", search="already", file="failed")
        assert answer.undo is not None
        commands: list[Any] = [first, answer.undo]
        for _ in range(100):
            command = chance.choice(commands)
            changes = {k: chance.choice(v) for k, v in fields.items() if chance.random() < 0.3}
            step = changes.pop("action_id", "docs")
            changes.setdefault("attempt", chance.randint(1, 5))
            try:
                receipt = desk.receipt(command, step, chance.choice(["made", "gone", "stuck"]), **changes)
                batch = desk.batch(command, [receipt])
            except ValueError:
                continue  # It would not have passed the door.
            said = await desk.tell(batch, chance.choice([BROWSER, EDITOR, ("chrome", "x")]))
            verdicts.add(said.verdict)
            states.add(said.state)
            if said.undo is not None:
                commands.append(said.undo)
    assert verdicts == {"accepted", "seen", "unknown"}
    assert states == {"restoring", "restore_failed", "restored"}
