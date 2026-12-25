"""A command reaches whoever has to carry it out, and every report gets its answer."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest

from cortex.libs.schemas.intervention import SuggestedAction
from cortex.services.intervention_engine.manifest import build_action_manifest
from cortex.services.suggesting.card import Suggestion
from cortex.storage.database import StorageError
from cortex.tests.support.clients import FakeClient, browser, editor
from cortex.tests.unit.suggestion_stage import MINUTE, Stage
from cortex.tests.unit.transaction_desk import plan

APPLY, RESTORE = "INTERVENTION_APPLY", "INTERVENTION_RESTORE"
STATE, REJECTED = "INTERVENTION_TRANSACTION_STATE", "INTERVENTION_RECEIPT_REJECTED"


@pytest.fixture
def stage() -> Stage:
    return Stage()


async def done(stage: Stage, *steps: str, by: FakeClient | None = None) -> None:
    """A suggestion was agreed to, and every step was made."""

    await stage.offers(*(steps or ("docs",)))
    await stage.press("do")
    await stage.says(by or stage.browser, **dict.fromkeys(steps or ("docs",), "made"))


# -- who does what ----------------------------------------------------------


async def offers_a_file_of_the_thesis(stage: Stage) -> None:
    step = SuggestedAction(
        action_id="here", action_type="open_workspace_file", label="parser.py",
        metadata={"repository": "github.com/me/thesis", "path": "src/parser.py", "line": 88},
    )  # fmt: skip
    written = plan(step, name="int_file")
    manifest = build_action_manifest(written, consent_policy=stage.desk.policy, clock=stage.clock)
    stage.desk.name = manifest.intervention_id
    assert await stage.card.offer(Suggestion("", manifest, written), stage.ask) is None


async def test_each_program_gets_the_command_that_it_is_needed_for(stage: Stage) -> None:
    await stage.offers("docs", "file")
    await stage.press("do")
    assert len(stage.commands(stage.browser)) == len(stage.commands(stage.editor)) == 1
    assert stage.window.told(APPLY) == []


async def test_a_page_opens_in_the_browser_in_which_the_button_was_pressed(stage: Stage) -> None:
    edge = stage.clients.comes(browser("edge_1", "edge"))
    await stage.offers("docs", hands={"browser": stage.browser.id})
    await stage.press("do", on=edge)
    assert (stage.browser.told(APPLY), len(edge.told(APPLY))) == ([], 1)


async def test_a_tab_is_brought_forward_by_the_browser_that_named_it(stage: Stage) -> None:
    tab = SuggestedAction(
        action_id="tab", action_type="highlight_tab", label="Go to the tab",
        metadata={
            "tab_id": 7, "page": "0123456789abcdef", "tab_title": "Docs", "site": "https://a.org",
        },
    )  # fmt: skip
    edge = stage.clients.comes(browser("edge_1", "edge"))
    written = plan(tab, "docs", name="int_tab")
    manifest = build_action_manifest(written, consent_policy=stage.desk.policy, clock=stage.clock)
    hands = {"browser": stage.browser.id}
    assert await stage.card.offer(Suggestion("adrift", manifest, written, hands), stage.ask) is None
    await stage.press("do", on=edge)
    assert (len(stage.browser.told(APPLY)), edge.told(APPLY)) == (1, [])


async def test_a_file_is_shown_by_the_window_that_named_it_else_by_the_one_used_last(
    stage: Stage,
) -> None:
    second = stage.clients.comes(editor("editor_2"))
    await stage.offers("file", hands={"editor": stage.editor.id})
    await stage.press("do")
    assert (len(stage.editor.told(APPLY)), second.told(APPLY)) == (1, [])

    other = Stage()
    second = other.clients.comes(editor("editor_2"))
    other.used = {other.editor.id: 2_000, second.id: 1_000}
    await other.offers("file")
    await other.press("do")
    assert (len(other.editor.told(APPLY)), second.told(APPLY)) == (1, [])


@pytest.mark.parametrize(
    ("first", "second", "goes_to"),
    [
        ({"repositories": ["github.com/me/other"]}, {"repositories": ["github.com/Me/Thesis"]}, 1),
        ({"file": {"repository": "github.com/me/thesis"}}, {}, 0),
        ({"repositories": ["github.com/me/thesis"]}, {"repositories": ["github.com/me/thesis"]}, 1),
        ({}, {"repositories": "nonsense", "file": "nonsense"}, 1),
    ],
)
async def test_a_file_in_a_repository_goes_to_the_window_that_has_it_open(
    stage: Stage, first: Mapping[str, Any], second: Mapping[str, Any], goes_to: int
) -> None:
    """The one used last if both have it, and also if nobody says that they have it."""

    windows = [stage.editor, stage.clients.comes(editor("editor_2"))]
    stage.used = {windows[0].id: 1_000, windows[1].id: 2_000}
    for window, report in zip(windows, (first, second), strict=True):
        window.answers["WORKSPACE_REPORT"] = lambda _, report=report: report  # type: ignore[misc]
    await offers_a_file_of_the_thesis(stage)
    await stage.press("do")
    assert [len(window.told(APPLY)) for window in windows] == [goes_to == 0, goes_to == 1]


async def test_if_one_program_is_missing_nothing_is_done_at_all(stage: Stage) -> None:
    await stage.offers("docs", "file")
    stage.clients.goes(stage.editor)
    await stage.press("do")
    assert stage.browser.told(APPLY) == []
    assert (await stage.desk.state(), stage.view.phase) == ("failed", "nothing")


@pytest.mark.parametrize("meanwhile", ["the permission has ended", "it was switched off"])
async def test_what_may_not_be_done_any_more_is_not_sent(
    stage: Stage, monkeypatch: pytest.MonkeyPatch, meanwhile: str
) -> None:
    """It takes a moment to find out which window has the file."""

    async def ask(what: str, payload: object = None, *, within: float) -> Mapping[str, Any]:
        if meanwhile == "it was switched off":
            await stage.desk.ladder.withdraw()
        else:
            stage.passes(MINUTE)
        return {"repositories": ["github.com/me/thesis"]}

    monkeypatch.setattr(stage.editor, "ask", ask)
    await offers_a_file_of_the_thesis(stage)
    await stage.press("do")
    assert stage.editor.told(APPLY) == []
    assert (await stage.desk.state(), stage.view.phase) == ("failed", "nothing")


async def test_an_undo_never_overtakes_the_command_it_takes_back(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.press("do")
    # Nobody answers in time, so it is taken back.
    stage.passes(60_000)
    await stage.desk.coordinator.close_what_is_over()
    await stage.messenger.tell_all()
    names = [name for name in stage.browser.names if name in (APPLY, RESTORE)]
    assert names == [APPLY, RESTORE]


# -- undos ------------------------------------------------------------------


async def test_only_whoever_made_a_change_is_asked_to_take_it_back(stage: Stage) -> None:
    second = stage.clients.comes(browser("browser_2"))
    await stage.offers("docs")
    await stage.press("do", on=stage.browser)
    await stage.says(stage.browser, docs="made")
    await stage.press("undo")
    assert (len(stage.browser.told(RESTORE)), second.told(RESTORE)) == (1, [])


async def test_an_undo_is_said_again_less_and_less_often_until_it_is_answered(
    stage: Stage,
) -> None:
    await done(stage)
    await stage.press("undo")
    for _ in range(10 * 12):
        stage.passes(5_000)
        await stage.messenger.tell_all()
    said = len(stage.undos(stage.browser))
    assert 5 <= said <= 20
    assert len({undo.restore_id for undo in stage.undos(stage.browser)}) == 1
    await stage.says(stage.browser, docs="undone")
    stage.passes(10 * MINUTE)
    await stage.messenger.tell_all()
    assert len(stage.undos(stage.browser)) == said


async def test_every_window_that_comes_back_hears_of_its_undo_not_only_the_first(
    stage: Stage,
) -> None:
    """One of two editor windows was away while somebody pressed Undo."""

    second = stage.clients.comes(editor("editor_2"))
    await stage.offers("file", hands={"editor": second.id})
    await stage.press("do")
    await stage.says(second, file="made")
    stage.clients.goes(second)
    await stage.press("undo")
    assert stage.editor.told(RESTORE) == second.told(RESTORE) == []
    back = stage.clients.comes(editor("editor_2"))
    await stage.messenger.tell(back, just_connected=True)
    assert len(back.told(RESTORE)) == 1
    assert (await stage.says(back, file="undone")).phase == "undone"


async def test_a_change_that_stays_is_let_go_of(stage: Stage) -> None:
    await done(stage)
    stage.passes(5 * MINUTE)
    await stage.desk.coordinator.close_what_is_over()
    await stage.messenger.tell_all()
    kept = stage.browser.told(STATE)[-1]
    assert (kept["state"], kept["intervention_id"], kept["manifest_sha256"]) == (
        "kept", stage.desk.name, stage.desk.manifest.manifest_sha256,
    )  # fmt: skip
    assert not any(state["state"] == "kept" for state in stage.window.told(STATE))


# -- reports ----------------------------------------------------------------


async def test_a_report_is_confirmed_to_whoever_sent_it_by_its_name(stage: Stage) -> None:
    await done(stage)
    [command] = stage.commands(stage.browser)
    [state] = stage.browser.told(STATE)
    receipt = stage.desk.memory.said[stage.desk.name, "docs"][2]
    assert (state["state"], state["authorization_id"]) == (
        "applied", command.authorization.authorization_id,
    )  # fmt: skip
    assert state["receipt_results"] == [
        {
            "receipt_id": receipt.receipt_id, "action_id": "docs", "status": "succeeded",
            "detail": "docs is made",
        }
    ]  # fmt: skip
    assert stage.window.told(STATE) == stage.editor.told(STATE) == []


async def test_the_same_report_again_is_confirmed_again(stage: Stage) -> None:
    await done(stage)
    await stage.says(stage.browser, docs="made")
    assert len(stage.browser.told(STATE)) == 2


async def test_a_report_nobody_asked_for_is_answered_once_and_for_all(stage: Stage) -> None:
    await stage.offers("docs")
    await stage.press("do")
    [command] = stage.commands(stage.browser)
    receipt = stage.desk.receipt(command, "docs", "made")
    stranger = stage.clients.comes(browser("browser_9"))
    said = stage.desk.batch(command, [receipt]).model_dump(mode="json")
    await stage.messenger.hear(stranger, said)
    [rejected] = stranger.told(REJECTED)
    assert (rejected["receipt_ids"], rejected["final"]) == ([receipt.receipt_id], True)
    assert rejected["reason"]


async def test_whoever_reports_about_something_erased_can_forget_it_too(stage: Stage) -> None:
    await done(stage)
    async with stage.desk.coordinator.forget():
        stage.desk.store.__init__()  # type: ignore[misc]
    await stage.says(stage.browser, docs="made")
    assert stage.browser.told(REJECTED)[-1]["final"] is True
    assert stage.browser.told(STATE)[-1]["state"] == "kept"


@pytest.mark.parametrize(
    ("said", "names"),
    [
        ({}, []), ({"receipts": "none"}, []), ({"receipts": [{"receipt_id": "r1"}, 3]}, ["r1"]),
    ],
)  # fmt: skip
async def test_a_report_nobody_can_read_is_not_waited_for_again(
    stage: Stage, said: dict[str, Any], names: list[str]
) -> None:
    await stage.messenger.hear(stage.browser, said)
    [rejected] = stage.browser.told(REJECTED)
    assert (rejected["receipt_ids"], rejected["final"]) == (names, True)


async def test_a_report_that_could_not_be_written_down_is_to_be_sent_again(
    stage: Stage, monkeypatch: pytest.MonkeyPatch
) -> None:
    await stage.offers("docs")
    await stage.press("do")

    async def full(*_: Any, **__: Any) -> None:
        raise StorageError("the disk is full")

    with monkeypatch.context() as patched:
        patched.setattr(stage.desk.store, "commit", full)
        await stage.says(stage.browser, docs="made")
    [rejected] = stage.browser.told(REJECTED)
    assert rejected["final"] is False
    assert (await stage.says(stage.browser, docs="made")).phase == "done"
