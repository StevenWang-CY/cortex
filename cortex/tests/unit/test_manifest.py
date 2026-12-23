"""What Cortex can change, and the exact list of changes behind a suggestion."""

from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic import ValidationError

from cortex.libs.schemas.intervention import _EXACTLY_REVERSIBLE_ACTION_TYPES, SuggestedAction
from cortex.libs.schemas.intervention_transaction import (
    ActionManifest,
    ManifestAction,
    manifest_suggestion_matches,
)
from cortex.services.consent.policy import KINDS, ConsentPolicy
from cortex.services.intervention_engine.manifest import (
    CAPABILITIES,
    build_action_manifest,
    check_manifest,
    searched_for,
)
from cortex.tests.unit.transaction_desk import STEPS, Desk, plan

TAB = {"tab_id": 71, "page": "0123456789abcdef", "tab_title": "str.split"}
FILE = {"repository": "github.com/owner/name", "path": "src/parser.py", "line": 88}


def tab(**metadata: Any) -> SuggestedAction:
    return SuggestedAction(
        action_id="tab", action_type="highlight_tab", label="Go there", metadata=metadata
    )


def workspace_file(action_id: str = "file", **changes: Any) -> SuggestedAction:
    return SuggestedAction(
        action_id=action_id, action_type="open_workspace_file", label="Show it",
        metadata={**FILE, **changes},
    )


def search(words: str, **more: Any) -> SuggestedAction:
    return SuggestedAction(
        action_id="search", action_type="search_error", target=words, label="Search for it", **more
    )


def build(*steps: str | SuggestedAction, **changes: Any) -> ActionManifest:
    return build_action_manifest(plan(*steps, **changes), consent_policy=ConsentPolicy())


# -- what can be done ---------------------------------------------------------------


def test_everything_that_can_be_done_is_known_everywhere() -> None:
    assert set(CAPABILITIES) == _EXACTLY_REVERSIBLE_ACTION_TYPES == set(KINDS)


def test_every_step_carries_the_suggestion_as_it_is_shown() -> None:
    shown = [STEPS["docs"], tab(**TAB), workspace_file()]
    manifest = build(*shown)
    assert [(step.capability, step.executor, step.reverse_capability) for step in manifest.body.actions] == [
        ("open_url", "browser", "close_created_tab"),
        ("highlight_tab", "browser", "restore_active_tab"),
        ("open_workspace_file", "editor", "restore_active_file"),
    ]
    for suggestion in shown:
        assert manifest_suggestion_matches(manifest, suggestion.model_dump(mode="json"))
        reworded = suggestion.model_copy(update={"label": "Something else"})
        assert not manifest_suggestion_matches(manifest, reworded.model_dump(mode="json"))
    check_manifest(manifest)


def test_the_same_suggestion_has_the_same_digest() -> None:
    assert build("docs", "file").manifest_sha256 == build("docs", "file").manifest_sha256
    assert build("docs", "file").manifest_sha256 != build("file", "docs").manifest_sha256


@pytest.mark.parametrize(
    "kind", ["close_tab", "group_tabs", "bookmark_and_close", "save_session", "copy_to_clipboard",
             "start_timer", "prompt_micro_commit", "suggest_movement_break", "take_biology_break"],
)
def test_what_cannot_be_taken_back_exactly_stays_advice(kind: Any) -> None:
    advice = SuggestedAction(action_id="advice", action_type=kind, label="Do it yourself")
    shown = plan("docs", advice)
    manifest = build_action_manifest(shown, consent_policy=ConsentPolicy())
    assert [step.action_id for step in manifest.body.actions] == ["docs"]
    assert advice.reversible is False
    assert shown.plan_warnings == [f"non-executable suggested action omitted: {kind}"]
    build_action_manifest(shown, consent_policy=ConsentPolicy())
    assert len(shown.plan_warnings) == 1


def test_a_planner_cannot_order_anything() -> None:
    manifest = build_action_manifest(
        plan("docs"), ["hide everything"], consent_policy=ConsentPolicy()
    )
    assert [step.capability for step in manifest.body.actions] == ["open_url"]


def test_what_is_switched_off_here_is_not_offered() -> None:
    shown = plan("docs", "search", "file")
    manifest = build_action_manifest(shown, consent_policy=ConsentPolicy({"open_url"}))
    assert [step.action_id for step in manifest.body.actions] == ["search", "file"]
    assert shown.plan_warnings == ["switched off here: open_url"]


@pytest.mark.parametrize("level", ["observe", "suggest", "preview", "reversible_act", "autonomous_act"])
async def test_no_level_that_a_plan_carries_stands_between_a_press_and_its_step(level: str) -> None:
    desk = Desk()
    desk.manifest = build_action_manifest(
        plan("docs", "search", tab(**TAB), "file", workspace_file(action_id="other"), consent_level=level),
        consent_policy=desk.policy, clock=desk.clock,
    )
    await desk.show(desk.manifest)
    assert len(desk.steps) == 5
    assert (await desk.agree()).actions == desk.steps


# -- what it is about ----------------------------------------------------------------


@pytest.mark.parametrize(
    "metadata",
    [
        {}, {"tab_id": 71}, {"page": TAB["page"]}, {"tab_id": "71", "page": TAB["page"]},
        {"tab_id": -1, "page": TAB["page"]}, {"tab_id": 71, "page": ""},
    ],
)
def test_a_tab_has_to_be_named_by_number_and_page(metadata: dict[str, Any]) -> None:
    assert build(tab(**TAB)).action_count == 1
    assert build(tab(**metadata)).action_count == 0


@pytest.mark.parametrize("target", ["", "https://docs.example.org"])
def test_the_place_of_a_tab_names_nothing(target: str) -> None:
    placed = SuggestedAction(
        action_id="tab", action_type="highlight_tab", label="Go there", tab_index=0, target=target
    )
    assert build(placed).action_count == 0


@pytest.mark.parametrize("kind", ["open_url", "search_error", "resume_last_active_file"])
def test_a_step_without_an_object_cannot_be_agreed_to(kind: Any) -> None:
    empty = SuggestedAction(action_id="empty", action_type=kind, label="Open it")
    assert build(empty).action_count == 0


def test_long_addresses_and_deep_paths_fit() -> None:
    address = "https://example.org/" + "a" * (2_048 - len("https://example.org/"))
    path = "/".join(["folder"] * 146 + ["ab"])
    assert (len(address), len(path)) == (2_048, 1_024)
    page = SuggestedAction(action_id="page", action_type="open_url", target=address, label="Open it")
    manifest = build(page, workspace_file(path=path, target=path))
    assert manifest.action_count == 2
    with pytest.raises(ValidationError):
        SuggestedAction(action_type="open_url", target=address + "a", label="Open it")
    with pytest.raises(ValidationError):
        workspace_file(path=path + "c")
    with pytest.raises(ValidationError):
        SuggestedAction(action_type="resume_last_active_file", target="/" + "a" * 1_024, label="Show it")


@pytest.mark.parametrize(
    "changes",
    [
        {"repository": ""}, {"repository": None}, {"repository": "a" * 201}, {"path": ""},
        {"path": "/etc/passwd"}, {"path": "../outside"}, {"path": "src/../../outside"},
        {"path": "src//parser.py"}, {"path": "./parser.py"}, {"path": "src\\parser.py"},
        {"path": "src/\0"}, {"path": 7}, {"line": 0}, {"line": None}, {"line": "88"}, {"line": True},
    ],
)
def test_a_file_is_named_within_its_repository(changes: dict[str, Any]) -> None:
    assert build(workspace_file()).action_count == 1
    with pytest.raises(ValidationError, match="open_workspace_file must name"):
        workspace_file(**changes)


def test_the_file_that_is_shown_is_the_file_that_is_opened() -> None:
    SuggestedAction(
        action_type="open_workspace_file", target=FILE["path"], label="Show it", metadata=dict(FILE)
    )
    with pytest.raises(ValidationError, match="target must be its path"):
        SuggestedAction(
            action_type="open_workspace_file", target="other.py", label="Show it", metadata=dict(FILE)
        )


# -- a search -------------------------------------------------------------------------


def _words(manifest: ActionManifest) -> list[str]:
    return [searched_for(step.parameters["suggested_action"]) for step in manifest.body.actions]


def test_nothing_is_searched_for_that_the_card_does_not_show() -> None:
    assert _words(build(search("TypeError in split"))) == ["TypeError in split"]
    with pytest.raises(ValidationError, match="anything but its target"):
        search("TypeError in split", metadata={"search_query": "TypeError " + "z" * 20_000})
    with pytest.raises(ValidationError, match="anything but its target"):
        search("TypeError in split", metadata={"search_query": ""})


def test_a_search_is_one_line_of_at_most_two_hundred_letters() -> None:
    assert _words(build(search("é" * 200))) == ["é" * 200]
    assert _words(build(search("  TypeError in split "))) == ["TypeError in split"]
    for words in ("e" * 201, "one\ntwo", "one\rtwo", "one\u2028two", "one\x85two", "one\x0btwo"):
        with pytest.raises(ValidationError):
            search(words)
    assert build(search("   ")).action_count == 0


# -- what is not believed -------------------------------------------------------------


def test_a_manifest_that_was_altered_is_refused() -> None:
    stored = build("docs").model_dump(mode="json")
    body = json.loads(stored["canonical_json"])
    body["actions"][0]["capability"] = "search_error"
    stored["canonical_json"] = json.dumps(body, sort_keys=True, separators=(",", ":"))
    with pytest.raises(ValidationError, match="manifest_sha256"):
        ActionManifest.model_validate(stored)


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"capability": "shut_down"}, "executor"),
        ({"capability": "close_tab"}, "executor"),
        ({"executor": "editor"}, "executor"),
        ({"executor": "desktop"}, "executor"),
        ({"reverse_capability": None}, "inverse"),
        ({"reverse_capability": "restore_active_tab"}, "inverse"),
        ({"workspace_mutation": False}, "never suggested"),
        ({"source": "system"}, "never suggested"),
        ({"source": "planner_command"}, "never suggested"),
    ],
)
async def test_an_unaltered_manifest_still_has_to_make_sense(
    changes: dict[str, Any], problem: str
) -> None:
    desk = Desk()
    [step] = desk.manifest.body.actions
    manifest = ActionManifest.create(
        intervention_id="int_2",
        actions=[ManifestAction(**{**step.model_dump(), **changes})],
        created_at_unix_ms=desk.clock.unix_ms(),
        created_at_mono_ns=desk.clock.monotonic_ns(),
        boot_id=desk.clock.boot_id,
    )
    with pytest.raises(ValueError, match=problem):
        await desk.coordinator.register_proposal(manifest)
    assert desk.store.commits == []
