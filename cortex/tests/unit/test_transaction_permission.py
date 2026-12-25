"""One press, one permission: who may agree to what, for how long, and handed to whom."""

from __future__ import annotations

import asyncio

import pytest

from cortex.libs.schemas.intervention_transaction import InterventionApplyCommand
from cortex.services.intervention_engine.manifest import MANIFEST_MS, PERMISSION_MS, renewed
from cortex.tests.unit.transaction_desk import BROWSER, EDITOR, MINUTE_MS, Desk

OFFER_MS = 5 * MINUTE_MS - PERMISSION_MS

# -- the press ------------------------------------------------------------------


async def test_a_press_covers_everything_that_was_on_the_card() -> None:
    desk = await Desk.open("docs", "search", "file")
    command = await desk.press("docs", "file", "search")
    assert isinstance(command, InterventionApplyCommand)
    assert command.authorization.authorized_action_ids == ("docs", "file", "search")
    assert [step.action_id for step in command.actions] == ["docs", "search", "file"]


async def test_nobody_agrees_to_a_part_of_a_suggestion() -> None:
    desk = await Desk.open("docs", "search")
    assert await desk.refused("docs") == "action_mismatch"
    assert await desk.refused("docs", "search", "something_else") == "action_mismatch"
    assert isinstance(await desk.press("docs", "search"), InterventionApplyCommand)


@pytest.mark.parametrize("then", ["on its way", "made", "failed", "undone", "stuck", "kept"])
async def test_a_suggestion_is_agreed_to_once(then: str) -> None:
    desk = await Desk.open()
    command = await desk.agree()
    if then != "on its way":
        await desk.say(command, docs="failed" if then == "failed" else "made")
    if then in ("undone", "stuck"):
        undo = await desk.undo()
        assert undo is not None
        await desk.say(undo, docs=then)
    if then == "kept":
        await desk.coordinator.put_away("int_1")
    assert await desk.refused("docs") == "transaction_closed"


async def test_a_permission_is_used_up_on_the_disk_before_the_command_exists() -> None:
    desk = await Desk.open()
    await desk.press("docs")
    stored = (await desk.store.load()).transactions["int_1"]
    assert stored.state == "applying"
    assert stored.authorizations[0].state == "consumed"
    assert stored.receipts == []


async def test_if_it_cannot_be_written_down_there_is_no_command() -> None:
    desk = await Desk.open()
    desk.store.fail = "before"
    with pytest.raises(OSError):
        await desk.press("docs")
    assert await desk.state() == "delivered"
    assert isinstance(await desk.press("docs"), InterventionApplyCommand)


async def test_changes_are_allowed_unless_they_are_switched_off() -> None:
    desk = await Desk.open()
    desk.coordinator.set_execution_mode("suggest_only")
    assert await desk.refused("docs") == "execution_mode_denied"
    desk.coordinator.set_execution_mode("authorized")
    assert isinstance(await desk.press("docs"), InterventionApplyCommand)


@pytest.mark.parametrize("mode", ["suggest_only", "research_autonomous", "", "AUTHORIZED"])
async def test_no_other_mode_allows_anything(mode: str) -> None:
    desk = await Desk.open(execution_mode=mode)
    assert await desk.refused("docs") == "execution_mode_denied"


async def test_only_what_was_offered_can_be_agreed_to() -> None:
    desk = await Desk.open()
    assert await desk.refused("docs", manifest_sha256="0" * 64) == "manifest_mismatch"
    assert await desk.refused("docs", intervention_id="int_2") == "unknown_intervention"


async def test_a_suggestion_that_was_not_shown_cannot_be_agreed_to() -> None:
    desk = Desk()
    await desk.coordinator.register_proposal(desk.manifest)
    assert await desk.refused("docs") == "transaction_closed"


async def test_the_same_press_counts_once_wherever_it_turns_up() -> None:
    desk = await Desk.open()
    await desk.agree()
    desk.name, desk.manifest = "int_2", desk.propose("int_2", "docs")
    await desk.show(desk.manifest)
    assert await desk.refused("docs", authorization_request_id="press_1") == "transaction_closed"
    assert isinstance(await desk.press("docs"), InterventionApplyCommand)


# -- how long -------------------------------------------------------------------


@pytest.mark.parametrize(("age", "good"), [(15_000, True), (15_001, False), (-5_000, True), (-5_001, False)])
async def test_a_press_is_from_just_now(age: int, good: bool) -> None:
    desk = await Desk.open()
    answer = await desk.press("docs", requested_at_unix_ms=desk.clock.unix_ms() - age)
    assert isinstance(answer, InterventionApplyCommand) is good
    if not good:
        assert answer.reason_code == "invalid_request"


async def test_whoever_agrees_in_the_last_moment_has_the_whole_time() -> None:
    desk = await Desk.open()
    desk.wait(OFFER_MS - 1)
    grant = (await desk.agree()).authorization
    assert grant.ttl_ms == PERMISSION_MS == 30_000
    # A participant refuses what outlives its manifest.
    assert grant.expires_at_unix_ms <= desk.manifest.expires_at_unix_ms
    desk.wait(PERMISSION_MS - 1)
    assert await desk.coordinator.close_what_is_over() == []


async def test_an_offer_ends_on_time_on_both_clocks() -> None:
    late = await Desk.open()
    late.wait(OFFER_MS)
    assert await late.refused("docs") == "transaction_closed"
    set_back = await Desk.open()
    set_back.wait(OFFER_MS)
    set_back.clock.jump_wall(-MINUTE_MS)
    assert await set_back.refused("docs") == "transaction_closed"


async def test_an_offer_ends_with_the_process_that_made_it() -> None:
    """Nobody else can say how old it is on a clock that cannot be set."""

    desk = await Desk.open()
    await desk.restart()
    assert await desk.state() == "abandoned"
    assert await desk.refused("docs") == "transaction_closed"


# -- who does it ----------------------------------------------------------------


async def test_a_command_is_handed_out_as_a_whole_and_once() -> None:
    desk = await Desk.open("docs", "file")
    command = await desk.press("docs", "file")
    name, owners = command.authorization.authorization_id, desk.owners(command)
    for part in ({"docs": BROWSER[1]}, {}, {**owners, "search": BROWSER[1]}):
        with pytest.raises(ValueError, match="as a whole"):
            await desk.coordinator.bind_dispatch_targets(name, part)
    await desk.coordinator.bind_dispatch_targets(name, owners)
    written = len(desk.store.commits)
    await desk.coordinator.bind_dispatch_targets(name, owners)
    assert len(desk.store.commits) == written
    with pytest.raises(ValueError, match="somebody else"):
        await desk.coordinator.bind_dispatch_targets(name, {**owners, "docs": "browser_2"})


async def test_nobody_else_is_handed_a_step_that_somebody_has_refused() -> None:
    """The first word about it has ended the approval, and whoever else could have done it had
    to be found out before."""

    desk = await Desk.open("file")
    command = await desk.press("file")
    name = command.authorization.authorization_id
    await desk.coordinator.bind_dispatch_targets(name, {"file": EDITOR[1]})
    assert (await desk.say(command, file="failed: This window has no such file")).state == "failed"
    with pytest.raises(ValueError, match="not in use"):
        await desk.coordinator.bind_dispatch_targets(name, {"file": "editor_2"})


async def test_a_permission_that_has_ended_is_not_handed_out() -> None:
    desk = await Desk.open()
    command = await desk.press("docs")
    desk.wait(PERMISSION_MS)
    with pytest.raises(ValueError, match="expired"):
        await desk.hand_out(command)


async def test_a_permission_that_was_given_up_is_not_handed_out() -> None:
    desk = await Desk.open()
    command = await desk.press("docs")
    await desk.coordinator.undo("int_1")
    assert await desk.state() == "failed"
    with pytest.raises(ValueError, match="not in use"):
        await desk.hand_out(command)


async def test_nothing_is_handed_out_after_consent_was_withdrawn() -> None:
    desk = await Desk.open()
    command = await desk.press("docs")
    await desk.ladder.withdraw()
    with pytest.raises(ValueError, match="withdrawn"):
        await desk.hand_out(command)
    assert await desk.state() == "failed", "nobody had the step yet, so nothing was done"
    with pytest.raises(ValueError, match="withdrawn"):
        await desk.hand_out(command)


async def test_whoever_had_the_step_when_consent_was_withdrawn_takes_it_back() -> None:
    desk = await Desk.open()
    command = await desk.agree()
    await desk.ladder.withdraw("open_url")
    with pytest.raises(ValueError, match="withdrawn"):
        await desk.hand_out(command)
    [undo] = await desk.undos()
    assert [back.action_id for back in undo.actions] == ["docs"]


async def test_consent_for_another_kind_of_change_holds_nothing_up() -> None:
    desk = await Desk.open()
    command = await desk.press("docs")
    await desk.ladder.withdraw("search_error")
    assert await desk.ladder.revision() > command.authorization.consent_revision
    await desk.hand_out(command)


async def test_a_command_nobody_knows_is_not_handed_out() -> None:
    desk = await Desk.open()
    with pytest.raises(ValueError, match="nobody here knows"):
        await desk.coordinator.bind_dispatch_targets("authz_made_up", {"docs": BROWSER[1]})


async def test_an_undo_goes_only_to_whoever_made_the_step() -> None:
    desk = await Desk.open("docs", "file")
    await desk.say(await desk.agree(), docs="made", file="made")
    undo = await desk.coordinator.undo("int_1")
    assert undo is not None
    bind, written = desk.coordinator.bind_dispatch_targets, len(desk.store.commits)
    for wrong in ({"docs": "browser_2"}, {"search": BROWSER[1]}, {}):
        with pytest.raises(ValueError, match="not made by"):
            await bind(undo.restore_id, wrong)
    # The editor is away. It gets its part when it is back.
    await bind(undo.restore_id, {"docs": BROWSER[1]})
    await bind(undo.restore_id, {"file": EDITOR[1]})
    assert len(desk.store.commits) == written, "an undo says itself who has to do it"


# -- consent --------------------------------------------------------------------


async def test_what_was_switched_off_since_it_was_offered_cannot_be_agreed_to() -> None:
    desk = await Desk.open("docs", "file")
    await desk.ladder.switch("open_url", on=False)
    assert await desk.refused("docs", "file") == "consent_denied"
    await desk.ladder.switch("open_url", on=True)
    assert isinstance(await desk.press("docs", "file"), InterventionApplyCommand)


async def test_consent_cannot_be_withdrawn_between_the_decision_and_the_disk() -> None:
    """A withdrawal comes before the decision, or after the permission is written."""

    desk = await Desk.open()
    writing, go_on = asyncio.Event(), asyncio.Event()
    commit = desk.store.commit

    async def slowly(*args: object, **kwargs: object) -> None:
        writing.set()
        await go_on.wait()
        await commit(*args, **kwargs)  # type: ignore[arg-type]

    desk.store.commit = slowly  # type: ignore[method-assign]
    press = asyncio.create_task(desk.press("docs"))
    await asyncio.wait_for(writing.wait(), 1)
    withdrawal = asyncio.create_task(desk.ladder.withdraw())
    await asyncio.sleep(0)
    assert not withdrawal.done()
    go_on.set()
    command = await asyncio.wait_for(press, 1)
    await asyncio.wait_for(withdrawal, 1)
    withdrawn = await desk.ladder.withdrawals()
    assert withdrawn.since("open_url", command.authorization.consent_revision)


async def test_two_suggestions_cannot_share_a_name() -> None:
    desk = await Desk.open()
    again = await desk.coordinator.register_proposal(desk.manifest)
    assert again.state == "delivered"
    with pytest.raises(ValueError, match="different manifest"):
        await desk.coordinator.register_proposal(desk.propose("int_1", "search"))


@pytest.mark.parametrize(
    "options",
    [
        {"undo_minutes": 0}, {"undo_minutes": 2 * 24 * 60 + 1}, {"terminal_retention_days": 0},
        {"max_terminal_transactions": 0},
    ],
)
def test_senseless_limits_are_refused(options: dict[str, int]) -> None:
    """After more than two days to undo, a participant could have let go before the last
    undo ends."""

    with pytest.raises(ValueError):
        Desk(**options)  # type: ignore[arg-type]
    assert Desk(undo_minutes=2 * 24 * 60)


# -- something else in its place ------------------------------------------------


async def test_what_stood_there_before_can_no_longer_be_agreed_to() -> None:
    """Somebody may press a button that was on the screen a moment ago."""

    desk = await Desk.open("docs")
    before = desk.manifest
    better = desk.propose("int_1", "search", "file")
    assert await desk.coordinator.offer_instead(better)
    assert await desk.refused("docs", manifest_sha256=before.manifest_sha256) == "manifest_mismatch"
    assert await desk.refused("docs", manifest_sha256=better.manifest_sha256) == "action_mismatch"
    command = await desk.press("search", "file", manifest_sha256=better.manifest_sha256)
    assert [step.action_id for step in command.actions] == ["search", "file"]
    kept = (await desk.store.load()).transactions["int_1"]
    assert kept.manifest == better


async def test_the_same_changes_can_be_offered_for_longer() -> None:
    desk = await Desk.open("docs")
    desk.wait(OFFER_MS - 1)
    longer = renewed(desk.manifest, desk.clock, lasts_ms=2 * MANIFEST_MS)
    assert longer.manifest_sha256 == desk.manifest.manifest_sha256
    assert await desk.coordinator.offer_instead(longer)
    desk.wait(OFFER_MS + 1)
    await desk.coordinator.close_what_is_over()
    # What somebody has seen of it before still names it.
    assert isinstance(await desk.press("docs"), InterventionApplyCommand)


@pytest.mark.parametrize("then", ["agreed", "over", "turned down", "unknown"])
async def test_once_it_is_decided_a_suggestion_stays_as_it_is(then: str) -> None:
    desk = await Desk.open("docs")
    if then == "agreed":
        await desk.agree()
    elif then == "over":
        desk.wait(OFFER_MS)
    elif then == "turned down":
        await desk.coordinator.put_away("int_1")
    name = "int_2" if then == "unknown" else "int_1"
    before = (await desk.store.load()).transactions
    assert not await desk.coordinator.offer_instead(desk.propose(name, "search"))
    assert (await desk.store.load()).transactions == before


async def test_nobody_can_offer_what_nobody_can_take_back() -> None:
    from cortex.tests.unit.transaction_desk import STEPS

    desk = await Desk.open("docs")
    forged = desk.propose("int_1", STEPS["docs"]).body.actions[0].model_copy(
        update={"reverse_capability": "none"}
    )
    manifest = type(desk.manifest).create(
        intervention_id="int_1", actions=[forged], created_at_unix_ms=desk.clock.unix_ms(),
        created_at_mono_ns=desk.clock.monotonic_ns(), boot_id=desk.clock.boot_id,
    )  # fmt: skip
    with pytest.raises(ValueError, match="invalid inverse"):
        await desk.coordinator.offer_instead(manifest)
