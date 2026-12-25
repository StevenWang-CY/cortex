"""The randomised study: chance decides whether something is said, and everything about
it can be checked afterwards."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import sqlite3
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.config.settings import EvalConfig
from cortex.libs.schemas.context import Diagnostic, EditorContext, TaskContext
from cortex.libs.schemas.intervention import SuggestedAction
from cortex.services.eval.policy_repository import PolicyLifecycleConflict, PolicyRepository
from cortex.services.eval.research_policy import ResearchPolicySettings, ResearchRandomizedPolicy
from cortex.services.eval.study import Drawn, RandomisedStudy, build_study
from cortex.services.noticing import Noticed
from cortex.storage.database import SQLiteDatabase
from cortex.tests.support.played_time import PlayedTime, in_played_time
from cortex.tests.unit.transaction_desk import Desk

SEED = "ab" * 32
NOTICED = Noticed(
    rule="same error",
    about="parser.py",
    headline="The same error for eight minutes.",
    summary="parser.py, line 88: bad",
    step=SuggestedAction(action_type="search_error", target="words", label="Search for words"),
    reasons=("It is there.",),
)


def config(epoch: str = "epoch-1") -> EvalConfig:
    return EvalConfig.model_validate(
        {
            "policy": "research_randomized",
            "outcome": {"reward_window_seconds": 60},
            "research": {
                "enabled": True,
                "study_id": "does-speaking-help",
                "study_epoch": epoch,
                "consent_version": "consent-1",
                "seed_hex": SEED,
            },
        }
    )


def screen(errors: int) -> TaskContext:
    found = [Diagnostic(severity="error", message="bad", line=n + 1, column=0) for n in range(errors)]
    return TaskContext(
        active_app="vscode",
        goal="",
        editor_context=EditorContext(file_path="parser.py", visible_range=(1, 40), diagnostics=found),
        browser_context=None,
    )


class Epoch:
    """One Mac that takes part, with a real database and a real desk."""

    def __init__(self, folder: Path, epoch: str = "epoch-1") -> None:
        self.desk = Desk()
        self.clock: FakeClock = self.desk.clock
        self.database = SQLiteDatabase(folder / "cortex.sqlite3", clock=self.clock)
        self.repository = PolicyRepository(self.database, clock=self.clock)
        self.seen: TaskContext | None = screen(3)
        study = build_study(
            config(epoch),
            self.repository,
            clock=self.clock,
            journal=self.desk.coordinator.get_transaction,
            context=self.look,
            session=lambda: "session-1",
        )
        assert study is not None
        self.study: RandomisedStudy = study

    async def look(self) -> TaskContext | None:
        return self.seen

    def wait(self, seconds: float) -> None:
        self.desk.wait(int(seconds * 1000))

    async def draw(self, speak: bool | None = None) -> Drawn:
        """Draw, or draw until chance says what a test needs."""

        while True:
            drawn = await self.study.draw(NOTICED, screen(3))
            if speak is None or drawn.speak is speak:
                return drawn

    async def row(self, drawn: Drawn) -> dict[str, Any]:
        rows = await self.repository.export_rows()
        return next(row for row in rows if row["decision"]["decision_id"] == str(drawn.decision))


@pytest.fixture
async def epoch(tmp_path: Path) -> AsyncIterator[Epoch]:
    epoch = Epoch(tmp_path)
    await epoch.study.start()
    yield epoch
    await epoch.database.close()


# -- whether there is one ---------------------------------------------------


def test_in_ordinary_use_there_is_no_study(tmp_path: Path) -> None:
    def nobody(*_: object) -> Any:
        raise AssertionError("nobody may be asked")

    clock = FakeClock()
    repository = PolicyRepository(SQLiteDatabase(tmp_path / "none.sqlite3", clock=clock), clock=clock)
    asks: dict[str, Any] = dict.fromkeys(("journal", "context", "session"), nobody)
    assert build_study(EvalConfig(), repository, clock=clock, **asks) is None


# -- drawing ----------------------------------------------------------------


async def test_silence_and_speaking_are_equally_likely(epoch: Epoch) -> None:
    drawn = [(await epoch.study.draw(NOTICED, screen(3))).speak for _ in range(200)]
    assert 70 <= sum(drawn) <= 130


async def test_whoever_has_the_seed_can_draw_every_one_of_them_again(epoch: Epoch) -> None:
    for _ in range(8):
        await epoch.draw()
    for row in await epoch.repository.export_rows():
        decision = row["decision"]
        names = "does-speaking-help", "epoch-1", decision["decision_point_id"], decision["random_counter"]
        message = "|".join(str(name) for name in names).encode()
        digest = hmac.new(bytes.fromhex(SEED), message, hashlib.sha256).digest()
        silent = int.from_bytes(digest[:8], "big") / 2**64 < 0.5
        assert decision["selected_arm"] == ("no_action" if silent else "suggest_only")
        assert decision["selected_probability"] == 0.5


async def test_no_draw_is_made_twice(epoch: Epoch) -> None:
    await asyncio.gather(*(epoch.study.draw(NOTICED, screen(3)) for _ in range(20)))
    rows = await epoch.repository.export_rows()
    assert sorted(row["decision"]["random_counter"] for row in rows) == list(range(20))


async def test_the_count_goes_on_after_a_restart_and_begins_anew_with_an_epoch(
    tmp_path: Path,
) -> None:
    for name, expected in (("epoch-1", [0]), ("epoch-1", [0, 1]), ("epoch-2", [0, 0, 1])):
        epoch = Epoch(tmp_path, name)
        await epoch.study.start()
        await epoch.draw()
        rows = await epoch.repository.export_rows()
        assert sorted(row["decision"]["random_counter"] for row in rows) == expected
        await epoch.database.close()


def test_a_state_that_was_changed_is_not_believed() -> None:
    settings = ResearchPolicySettings("study", "epoch-1", "consent-1", SEED, "ef" * 32)
    policy = ResearchRandomizedPolicy(settings, clock=FakeClock())
    kept = {**policy.state(), "counter": 7}
    with pytest.raises(ValueError, match="checksum"):
        ResearchRandomizedPolicy(settings, clock=FakeClock(), state=kept)


async def test_the_record_names_nothing_that_was_on_the_screen(epoch: Epoch) -> None:
    row = await epoch.row(await epoch.draw())
    assert row["decision"]["context"] == {
        "schema_version": "policy-context/4.0",
        "rule": "same error",
        "tab_count": 0,
        "error_count": 3,
        "hour_utc": 17,
    }
    assert "parser.py" not in str(row)


# -- what was done with a draw ----------------------------------------------


async def test_silence_is_written_down_at_once(epoch: Epoch) -> None:
    row = await epoch.row(await epoch.draw(speak=False))
    assert (row["delivery"]["status"], row["delivery"]["reason"]) == (
        "not_applicable", "selected_no_action",
    )  # fmt: skip


async def test_whether_it_was_shown_is_said_once(epoch: Epoch) -> None:
    drawn = await epoch.draw(speak=True)
    assert (await epoch.row(drawn))["delivery"] is None
    await drawn.not_shown("nobody could see it")
    row = await epoch.row(drawn)
    assert (row["delivery"]["status"], row["delivery"]["reason"]) == (
        "not_delivered", "nobody could see it",
    )  # fmt: skip
    with pytest.raises(PolicyLifecycleConflict):
        await drawn.shown("int_1")


# -- what came of it --------------------------------------------------------


async def _closed(epoch: Epoch, drawn: Drawn, *, errors: int | None = 3) -> dict[str, Any]:
    """Let the window close, with so many errors left on the screen."""

    epoch.wait(60)
    epoch.seen = None if errors is None else screen(errors)
    await epoch.study.finish_what_is_due()
    return await epoch.row(drawn)


async def _offered(epoch: Epoch, story: Callable[[Desk], Any] | None = None) -> Drawn:
    drawn = await epoch.draw(speak=True)
    await epoch.desk.show(epoch.desk.manifest)
    await drawn.shown(epoch.desk.name)
    if story is not None:
        await story(epoch.desk)
    return drawn


async def _done(desk: Desk) -> None:
    await desk.say(await desk.agree(), docs="made")


async def _undone(desk: Desk) -> None:
    await _done(desk)
    undo = await desk.undo()
    assert undo is not None
    await desk.say(undo, docs="undone")


async def _turned_down(desk: Desk) -> None:
    await desk.coordinator.abandon(desk.name, "turned_down")


async def _failed(desk: Desk) -> None:
    await desk.say(await desk.agree(), docs="failed")


@pytest.mark.parametrize(
    ("story", "outcome", "worth"),
    [
        (None, None, 0.0),
        (_done, "done", 0.5),
        (_undone, "undone", -0.5),
        (_turned_down, "turned_down", -0.25),
        (_failed, "failed", -0.5),
    ],
)
async def test_the_journal_says_what_came_of_a_suggestion(
    epoch: Epoch, story: Callable[[Desk], Any] | None, outcome: str | None, worth: float
) -> None:
    row = await _closed(epoch, await _offered(epoch, story))
    assert row["outcome"]["status"] == "finalized"
    assert row["reward"]["components"]["outcome"] == outcome
    assert row["reward"]["value"] == pytest.approx(worth)


async def test_the_same_is_measured_after_silence_and_after_speaking(epoch: Epoch) -> None:
    """Otherwise the comparison would be of two measures and not of two arms."""

    silent = await _closed(epoch, await epoch.draw(speak=False), errors=1)
    assert silent["reward"]["components"]["outcome_observable"] is False
    spoken = await _closed(epoch, await _offered(epoch), errors=1)
    assert spoken["reward"]["components"]["outcome_observable"] is True
    assert silent["reward"]["value"] == spoken["reward"]["value"] == pytest.approx(0.25)


async def test_nothing_is_said_about_a_window_before_it_closes(epoch: Epoch) -> None:
    drawn = await epoch.draw(speak=False)
    epoch.wait(59)
    await epoch.study.finish_what_is_due()
    assert (await epoch.row(drawn))["outcome"] is None


async def test_a_window_closes_once(epoch: Epoch) -> None:
    drawn = await epoch.draw(speak=False)
    first = await _closed(epoch, drawn, errors=0)
    epoch.seen = screen(9)
    await epoch.study.finish_what_is_due()
    again = await epoch.repository.finalize(drawn.decision, final_snapshot={"error_count": 9})
    assert again.already_finalized
    assert await epoch.row(drawn) == first


async def test_what_nobody_saw_is_missing_and_not_made_up(epoch: Epoch) -> None:
    row = await _closed(epoch, await epoch.draw(speak=False), errors=None)
    assert (row["outcome"]["status"], row["outcome"]["missingness_reason"]) == (
        "censored", "post_snapshot_unavailable",
    )  # fmt: skip


async def test_what_is_seen_long_after_the_window_says_nothing_about_it(epoch: Epoch) -> None:
    drawn = await epoch.draw(speak=False)
    epoch.wait(61)
    row = await _closed(epoch, drawn, errors=0)
    assert (row["outcome"]["status"], row["outcome"]["missingness_reason"]) == (
        "censored", "finalized_late",
    )  # fmt: skip


async def test_after_a_restart_of_the_mac_nobody_can_compare(epoch: Epoch) -> None:
    drawn = await epoch.draw(speak=False)
    epoch.wait(60)
    row = await epoch.repository.finalize(
        drawn.decision, final_snapshot={"error_count": 0, "boot_id": str(uuid4())}
    )
    assert row.outcome_status == "censored"


async def test_a_suggestion_in_the_window_of_another_one_is_noted(epoch: Epoch) -> None:
    first = await _offered(epoch)
    epoch.wait(1)
    second = await epoch.draw(speak=True)
    await second.shown("int_2")
    row = await _closed(epoch, first)
    assert row["outcome"]["contamination"] == ["overlapping_policy_delivery"]


async def test_a_draw_that_nobody_carried_out_was_not_shown(epoch: Epoch) -> None:
    """The process may have ended in between."""

    row = await _closed(epoch, await epoch.draw(speak=True))
    assert (row["delivery"]["status"], row["delivery"]["reason"]) == (
        "not_delivered", "delivery_missing_at_window_close",
    )  # fmt: skip


async def test_a_decision_that_was_promised_another_measure_does_not_get_this_one(
    epoch: Epoch,
) -> None:
    await epoch.draw()

    def older(connection: sqlite3.Connection) -> None:
        for table in ("policy_decisions", "policy_outcome_windows"):
            connection.execute(f"UPDATE {table} SET reward_version='helpfulness-v2'")

    await epoch.database.transaction(older)
    epoch.wait(60)
    await epoch.study.finish_what_is_due()
    [row] = await epoch.repository.export_rows()
    assert (row["outcome"]["status"], row["outcome"]["missingness_reason"]) == (
        "censored", "another_reward_definition",
    )  # fmt: skip


async def test_what_was_stored_is_checked_at_the_start(epoch: Epoch) -> None:
    await _closed(epoch, await epoch.draw(speak=False))
    await epoch.repository.assert_integrity()

    def changed(connection: sqlite3.Connection) -> None:
        connection.execute("UPDATE policy_rewards SET reward_value=1.0")

    await epoch.database.transaction(changed)
    with pytest.raises(RuntimeError, match="checksum"):
        await epoch.study.start()


# -- by itself ---------------------------------------------------------------


def test_it_comes_back_when_a_window_closes_and_looks_at_nothing_before(tmp_path: Path) -> None:
    async def life(time: PlayedTime) -> None:
        database = SQLiteDatabase(tmp_path / "cortex.sqlite3", clock=time.clock)
        repository = PolicyRepository(database, clock=time.clock)
        looked: list[int] = []

        async def look() -> TaskContext:
            looked.append(time.clock.unix_ms())
            return screen(1)

        async def journal(_: str) -> None:
            return None

        study = build_study(
            config(), repository, clock=time.clock, journal=journal, context=look,
            session=lambda: "session-1",
        )  # fmt: skip
        assert study is not None
        await study.start()
        running = asyncio.create_task(study.run())
        assert await time.passes(3_600) == [], "no window is open"
        began = time.clock.unix_ms()
        first = await study.draw(NOTICED, screen(3))
        await time.passes(20)
        await study.draw(NOTICED, screen(3))
        await time.passes(39)
        assert looked == []
        await time.passes(60)
        assert [round((at - began) / 1000) for at in looked] == [60, 80]
        (row, _) = await repository.export_rows()
        assert row["decision"]["decision_id"] == str(first.decision)
        assert row["outcome"]["status"] == "finalized"
        assert await time.passes(3_600) == []
        running.cancel()
        await database.close()

    in_played_time(life)
