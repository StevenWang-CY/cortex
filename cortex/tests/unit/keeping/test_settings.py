"""What somebody chose holds at once, and still holds after a restart and an update."""

from __future__ import annotations

from typing import Any

import pytest

from cortex.libs.config import settings
from cortex.libs.config.settings import CortexConfig, LLMConfig
from cortex.libs.schemas.privacy import Standing
from cortex.libs.schemas.settings import Chosen
from cortex.services.keeping.record import Record
from cortex.services.keeping.settings import (
    NO_SUCH,
    OTHER_TERMS,
    READ_ONE_FIRST,
    SWITCH_ON_FIRST,
    Over,
    Settings,
    claude_as_chosen,
    from_config,
    from_older,
)
from cortex.services.llm_engine import standing
from cortex.services.llm_engine.standing import given
from cortex.tests.support.shelf import Shelf

TERMS = "context-disclosure-v1"


class World:
    def __init__(self, shelf: Shelf, **llm: Any) -> None:
        self.config = CortexConfig()
        self.heard: list[frozenset[str]] = []
        self.settings = Settings(shelf, self.config, self.heard.append)


async def begin(shelf: Shelf) -> World:
    world = World(shelf)
    await world.settings.load()
    return world


async def test_at_first_the_configuration_holds(shelf: Shelf) -> None:
    world = await begin(shelf)
    assert world.settings.now == from_config(world.config) == Chosen()
    assert (world.settings.nothing_chosen, world.heard) == (True, [])


async def test_a_change_holds_at_once_and_after_a_restart(shelf: Shelf) -> None:
    world = await begin(shelf)
    assert await world.settings.change({"verbose": True, "break_after_minutes": 90}) == {}
    assert (world.settings.now.verbose, world.settings.now.break_after_minutes) == (True, 90)
    assert world.heard == [{"verbose", "break_after_minutes"}]
    again = await begin(shelf)
    assert again.settings.now == world.settings.now
    assert (again.settings.nothing_chosen, again.heard) == (False, [{"verbose", "break_after_minutes"}])


async def test_it_holds_before_it_is_on_the_disk_and_is_told_after(shelf: Shelf) -> None:
    heard: list[tuple[str, bool]] = []

    def hears(what: str) -> None:
        heard.append((what, "90" in shelf.written.get("settings", "")))

    kept = Settings(shelf, CortexConfig(), lambda names: hears("holds"), lambda: hears("is told"))
    await kept.change({"break_after_minutes": 90})
    assert heard == [("holds", False), ("is told", True)]
    shelf.broken = True
    await kept.change({"verbose": True})
    assert len(heard) == 4 and not kept.written, "it is told as well if it cannot be written"


async def test_what_was_so_before_is_no_change(shelf: Shelf) -> None:
    world = await begin(shelf)
    await world.settings.change({"verbose": False})
    assert (world.heard, world.settings.nothing_chosen) == ([], False)


@pytest.mark.parametrize("answer", ["every", "never", "now and then"])
async def test_there_are_three_answers_about_breaks(shelf: Shelf, answer: str) -> None:
    world = await begin(shelf)
    assert world.settings.now.offer_breaks == "now and then", "that is what nobody chose"
    await world.settings.change({"offer_breaks": "never" if answer == "now and then" else "now and then"})
    assert await world.settings.change({"offer_breaks": answer}) == {}
    assert (await begin(shelf)).settings.now.offer_breaks == answer


async def test_a_reason_that_is_switched_off_is_kept_by_its_name(shelf: Shelf) -> None:
    world = await begin(shelf)
    assert await world.settings.change({"reasons_off": ["adrift", "scattered"]}) == {}
    assert (await begin(shelf)).settings.now.reasons_off == ("adrift", "scattered")
    assert list(await world.settings.change({"reasons_off": "adrift"})) == ["reasons_off"]


async def test_what_nobody_chose_follows_the_configuration(shelf: Shelf) -> None:
    world = await begin(shelf)
    await world.settings.change({"verbose": True})
    later = World(shelf)
    later.config.intervention.max_interventions_per_hour = 3
    later.settings = Settings(shelf, later.config, later.heard.append)
    await later.settings.load()
    assert (later.settings.now.suggestions_an_hour, later.settings.now.verbose) == (3, True)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("break_after_minutes", 5), ("dollars_a_day", 0), ("dollars_a_day", float("nan")),
        ("execution_mode", "research_autonomous"), ("keyboard_and_mouse", "perhaps"),
        ("verbose", "perhaps"), ("offer_breaks", "sometimes"),
    ],
)  # fmt: skip
async def test_what_cannot_hold_is_refused_by_name_and_the_rest_holds(
    shelf: Shelf, name: str, value: object
) -> None:
    world = await begin(shelf)
    refused = await world.settings.change({name: value, "suggestions": False})
    assert list(refused) == [name] and refused[name]
    assert world.settings.now == Chosen(suggestions=False)
    assert (await begin(shelf)).settings.now == Chosen(suggestions=False)


async def test_a_name_nobody_knows_is_refused(shelf: Shelf) -> None:
    world = await begin(shelf)
    assert await world.settings.change({"sensitivity": 3}) == {"sensitivity": NO_SUCH}


async def test_no_limit_can_be_chosen(shelf: Shelf) -> None:
    world = await begin(shelf)
    assert await world.settings.change({"dollars_a_day": None, "suggestions_an_hour": None}) == {}
    now = (await begin(shelf)).settings.now
    assert (now.dollars_a_day, now.suggestions_an_hour) == (None, None)


async def test_claude_needs_a_yes_to_the_terms_that_hold(shelf: Shelf) -> None:
    world = await begin(shelf)
    assert await world.settings.change({"claude": True}) == {"claude": OTHER_TERMS}
    assert await world.settings.change({"claude": True, "claude_terms": "older"}) == {
        "claude": OTHER_TERMS
    }
    assert not world.settings.now.claude
    assert await world.settings.change({"claude": True, "claude_terms": TERMS}) == {}
    assert (await begin(shelf)).settings.now.claude


async def test_an_update_of_the_terms_switches_claude_off(
    shelf: Shelf, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = await begin(shelf)
    await world.settings.change({"claude": True, "claude_terms": TERMS})
    monkeypatch.setattr(settings, "TERMS", "context-disclosure-v2")
    later = await begin(shelf)
    assert not later.settings.now.claude


async def test_a_change_that_cannot_be_written_down_still_holds_and_is_known(shelf: Shelf) -> None:
    world = await begin(shelf)
    shelf.broken = True
    assert await world.settings.change({"verbose": True}) == {}
    assert (world.settings.now.verbose, world.settings.written) == (True, False)


async def test_quiet_hours_are_kept_by_the_hour_and_in_order(shelf: Shelf) -> None:
    world = await begin(shelf)
    wanted = {"monday": [[18, 24], [9, 11], [10, 12]], "sunday": []}
    assert await world.settings.change({"quiet_hours": wanted}) == {}
    assert world.settings.now.quiet_hours == {"monday": ((9, 12), (18, 24))}
    assert (await begin(shelf)).settings.now.quiet_hours == {"monday": ((9, 12), (18, 24))}


async def test_quiet_hours_that_make_no_sense_are_left_out_and_the_others_hold(
    shelf: Shelf, caplog: pytest.LogCaptureFixture
) -> None:
    world = await begin(shelf)
    wanted = {"monday": [[9, 11], [22, 6], "noon"], "someday": [[1, 2]]}
    assert await world.settings.change({"quiet_hours": wanted}) == {}
    assert world.settings.now.quiet_hours == {"monday": ((9, 11),)}
    (line,) = [record.getMessage() for record in caplog.records if "make no sense" in record.message]
    assert "3" in line


@pytest.mark.parametrize(("named", "all_of_them"), [(["llm"], True), ((), False), (True, True)])
async def test_a_window_may_still_name_the_parts_that_are_to_write_more(
    shelf: Shelf, named: object, all_of_them: bool
) -> None:
    world = await begin(shelf)
    assert await world.settings.change({"verbose": named}) == {}
    assert world.settings.now.verbose is all_of_them


# -- Claude -----------------------------------------------------------------


def test_claude_is_asked_as_it_was_chosen_and_the_configuration_stays_as_it_is() -> None:
    base = LLMConfig(provider="vertex", model_default="claude-opus-5-6", google_region="eu")
    untouched = base.model_copy(deep=True)
    chosen = Chosen(
        claude=True, claude_terms=TERMS, claude_through="bedrock", bedrock_region="eu-west-1",
        dollars_a_day=None,
    )  # fmt: skip
    now = claude_as_chosen(chosen, base)
    assert (now.provider, now.bedrock.aws_region, now.daily_cost_budget_usd) == (
        "bedrock", "eu-west-1", None,
    )  # fmt: skip
    assert now.privacy.external_transport_enabled
    assert (now.model_default, now.google_region) == ("claude-opus-5-6", "eu")
    off = claude_as_chosen(chosen.model_copy(update={"claude": False}), now)
    assert (off.privacy.planner_mode, off.privacy.consent_revision) == ("no_llm", "")
    assert not off.privacy.external_transport_enabled
    assert base == untouched


async def test_where_amazon_is_asked_can_be_chosen(shelf: Shelf) -> None:
    world = await begin(shelf)
    assert world.settings.now.bedrock_region == "us-east-2"
    assert await world.settings.change({"bedrock_region": "eu-central-1"}) == {}
    assert list(await world.settings.change({"bedrock_region": "Frankfurt"})) == ["bedrock_region"]
    assert (await begin(shelf)).settings.now.bedrock_region == "eu-central-1"


async def test_the_code_stays_here_until_somebody_switches_that_on(shelf: Shelf) -> None:
    world = await begin(shelf)
    assert not world.settings.now.claude_code
    assert await world.settings.change({"claude_code": True}) == {}
    assert (await begin(shelf)).settings.now.claude_code


# -- that Claude may go ahead -------------------------------------------------


async def ahead(shelf: Shelf, **change: Any) -> World:
    """Somebody has switched Claude on, has read an example, and has said "Go ahead"."""

    world = await begin(shelf)
    await world.settings.change({"claude": True, "claude_terms": TERMS, **change})
    assert await world.settings.go_ahead(example(world)) == {}
    return world


def example(world: World) -> Standing:
    now = world.settings.now
    return given(claude_as_chosen(now, world.config.llm), code=now.claude_code, at=1_900_000_000_000)


async def test_go_ahead_holds_after_a_restart(shelf: Shelf) -> None:
    world = await ahead(shelf)
    assert world.heard[-1] == {"claude_ahead"}
    kept = (await begin(shelf)).settings.now.claude_ahead
    assert kept == world.settings.now.claude_ahead == example(world)
    assert kept is not None and (kept.code, kept.receiver) == (False, "Anthropic")


async def test_nobody_can_say_it_without_an_example(shelf: Shelf) -> None:
    world = await begin(shelf)
    assert await world.settings.go_ahead(example(world)) == {"claude_ahead": SWITCH_ON_FIRST}
    wanted = {"claude": True, "claude_terms": TERMS, "claude_ahead": example(world).model_dump()}
    assert await world.settings.change(wanted) == {"claude_ahead": READ_ONE_FIRST}
    assert (world.settings.now.claude, world.settings.now.claude_ahead) == (True, None)
    # It was for Anthropic, and somebody else has been chosen while they read.
    read = example(world)
    await world.settings.change({"claude_through": "vertex"})
    assert await world.settings.go_ahead(read) == {"claude_ahead": READ_ONE_FIRST}
    assert world.settings.now.claude_ahead is None


async def test_it_is_taken_back_with_one_change(shelf: Shelf) -> None:
    world = await ahead(shelf)
    assert await world.settings.change({"claude_ahead": None}) == {}
    assert (world.heard[-1], world.settings.over) == ({"claude_ahead"}, None)
    assert (await begin(shelf)).settings.now.claude_ahead is None


@pytest.mark.parametrize(
    ("change", "instead"),
    [
        ({"claude_through": "bedrock"}, "Amazon Bedrock, in the United States"),
        ({"claude": True, "claude_through": "vertex"}, "Google Vertex AI, wherever there is room"),
    ],
)
async def test_it_is_over_if_somebody_else_would_get_it_and_that_is_known(
    shelf: Shelf, change: dict[str, Any], instead: str
) -> None:
    world = await ahead(shelf)
    await world.settings.change(change)
    assert world.settings.now.claude and world.settings.now.claude_ahead is None
    assert "claude_ahead" in world.heard[-1]
    ended = Over("another_receiver", "Anthropic", 30, instead, 0)
    assert world.settings.over == ended
    # It does not come back when that is changed back, and why it ended is still known.
    await world.settings.change({"claude_through": "direct"})
    later = await begin(shelf)
    assert later.settings.now.claude_ahead is None
    assert later.settings.over == ended
    await later.settings.go_ahead(example(later))
    assert later.settings.over is None


async def test_it_is_over_in_another_region_with_another_place(shelf: Shelf) -> None:
    world = await ahead(shelf, claude_through="bedrock")
    await world.settings.change({"bedrock_region": "us-west-2"})
    assert world.settings.now.claude_ahead is not None, "still in the United States"
    await world.settings.change({"bedrock_region": "eu-west-1"})
    assert world.settings.now.claude_ahead is None
    assert world.settings.over == Over(
        "another_receiver", "Amazon Bedrock, in the United States", 0,
        "Amazon Bedrock, wherever there is room", 0,
    )  # fmt: skip


async def test_it_is_over_once_the_code_would_go_along_and_they_have_read_none(
    shelf: Shelf,
) -> None:
    world = await ahead(shelf)
    await world.settings.change({"claude_code": True})
    assert (world.settings.now.claude_code, world.settings.now.claude_ahead) == (True, None)
    assert world.settings.over == Over("with_the_code", "Anthropic", 30, "Anthropic", 30)
    # Whoever has read one with code lets less go, too.
    await world.settings.go_ahead(example(world))
    await world.settings.change({"claude_code": False})
    assert world.settings.now.claude_ahead is not None and world.settings.over is None


async def test_it_is_over_with_a_model_of_which_they_keep_everything_for_longer(
    shelf: Shelf, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nobody has touched a setting. An update asks another model."""

    await ahead(shelf, claude_through="bedrock")
    monkeypatch.setenv("CORTEX_LLM__MODEL_DEFAULT", "claude-opus-5-6")
    later = await begin(shelf)
    assert later.settings.now.claude and later.settings.now.claude_ahead is None
    receiver = "Amazon Bedrock, in the United States"
    assert later.settings.over == Over("kept_longer", receiver, 0, receiver, 30)


async def test_it_is_over_with_another_list_of_what_may_go(
    shelf: Shelf, monkeypatch: pytest.MonkeyPatch
) -> None:
    await ahead(shelf)
    monkeypatch.setattr(standing, "LIST", "3")
    later = await begin(shelf)
    assert (later.settings.now.claude, later.settings.now.claude_ahead) == (True, None)
    assert later.settings.over == Over("other_terms", "Anthropic", 30, "Anthropic", 30)
    # An update that takes the change back does not bring the permission back.
    monkeypatch.undo()
    assert (await begin(shelf)).settings.now.claude_ahead is None


async def test_whoever_switches_claude_off_has_decided_that_themselves(shelf: Shelf) -> None:
    world = await ahead(shelf)
    await world.settings.change({"claude": False})
    assert (world.settings.now.claude_ahead, world.settings.over) == (None, None)
    await world.settings.change({"claude": True})
    assert world.settings.now.claude_ahead is None


async def test_a_permission_from_an_older_version_is_none_and_they_read_that(shelf: Shelf) -> None:
    older = {"given_at": 5, "kinds": {"noticed": True}, "revision": TERMS, "receiver": "Anthropic"}
    chosen = {
        "claude": True, "claude_terms": TERMS, "claude_through": "direct", "claude_ahead": older,
        "claude_kinds": {"noticed": True, "editor_content": True},
    }  # fmt: skip
    await Record(shelf, "settings", lambda: {"chosen": chosen, "over": "nobody knows"}).write()
    world = await begin(shelf)
    assert (world.settings.now.claude, world.settings.now.claude_ahead) == (True, None)
    assert not world.settings.now.claude_code, "they had said yes to other lines than these"
    assert world.settings.over == (await begin(shelf)).settings.over
    assert world.settings.over is not None and world.settings.over.why == "other_terms"


# -- what windows up to 0.6 kept --------------------------------------------

OLDER = {
    "webcam_enabled": True, "input_telemetry_enabled": False, "interventions_enabled": False,
    "sensitivity": "medium", "entry_threshold": 0.85, "cooldown_seconds": 120, "quiet_mode": True,
    "quiet_duration_minutes": 30, "llm_mode": "direct", "llm_planner_mode": "external_redacted",
    "external_context_enabled": True, "llm_context_consent_revision": TERMS,
    "llm_context_sources": {"tab_titles": True}, "debug_capture": False, "debug_llm": True,
    "daily_llm_budget_usd": 2.5, "palette_variant": "warm",
    "weekly_schedule": {"monday": ["on", "quiet", "off", "on"], "sunday": ["off"] * 4, "bad": [1]},
}  # fmt: skip


async def test_an_update_takes_over_what_the_window_had_kept(shelf: Shelf) -> None:
    world = await begin(shelf)
    await world.settings.take_over(OLDER)
    assert world.settings.now == Chosen(
        keyboard_and_mouse=False, suggestions=False,
        claude=True, claude_terms=TERMS, claude_through="direct", dollars_a_day=2.5,
        verbose=True, quiet_hours={"monday": ((12, 18),), "sunday": ((6, 24),)},
    )  # fmt: skip


async def test_a_yes_to_claude_is_a_yes_to_one_receiver(shelf: Shelf) -> None:
    """Another default, with an update, sends nobody's screen to somebody else."""

    world = await begin(shelf)
    await world.settings.change({"claude": True, "claude_terms": TERMS})
    later = World(shelf)
    later.config.llm.provider = "vertex"
    later.settings = Settings(shelf, later.config, later.heard.append)
    await later.settings.load()
    assert (later.settings.now.claude, later.settings.now.claude_through) == (True, "direct")


async def test_whoever_has_used_claude_through_bedrock_stays_there(shelf: Shelf) -> None:
    """There was nothing else at first, and nobody wrote down that it was theirs."""

    agreed = {"claude": True, "claude_terms": TERMS}
    await Record(shelf, "settings", lambda: {"chosen": agreed}).write()
    assert (await begin(shelf)).settings.now.claude_through == "bedrock"
    older = {
        "llm_planner_mode": "external_redacted", "external_context_enabled": True,
        "llm_context_consent_revision": TERMS,
    }  # fmt: skip
    assert from_older(older, TERMS) == {**agreed, "claude_through": "bedrock"}
    assert "claude_through" not in from_older({"llm_planner_mode": "no_llm"}, TERMS)


async def test_what_everybody_had_was_nobodys_choice(shelf: Shelf) -> None:
    """Whoever has never touched it gets the better default."""

    world = await begin(shelf)
    await world.settings.take_over({"cooldown_seconds": 60, "interventions_enabled": True})
    assert world.settings.now == Chosen()


async def test_it_is_taken_over_once_and_not_after_a_choice(shelf: Shelf) -> None:
    world = await begin(shelf)
    await world.settings.change({"suggestions": True})
    await world.settings.take_over(OLDER)
    assert world.settings.now == Chosen()
    again = await begin(shelf)
    await again.settings.take_over(OLDER)
    assert again.settings.now == Chosen()


@pytest.mark.parametrize(
    ("kept", "claude"),
    [
        ({"llm_mode": "rule_based", "llm_planner_mode": "external_redacted"}, False),
        ({"llm_planner_mode": "no_llm"}, False),
        ({**OLDER, "external_context_enabled": False}, False),
        ({**OLDER, "llm_context_consent_revision": "older"}, False),
        (OLDER, True),
    ],
)
def test_nothing_but_a_full_yes_to_claude_is_taken_for_one(
    kept: dict[str, Any], claude: bool
) -> None:
    assert from_older(kept, TERMS)["claude"] is claude


@pytest.mark.parametrize(
    ("kept", "dollars"), [(0, None), (0.0, None), (-1, None), (3, 3.0), ("nan", 1.5), ("x", 1.5), (None, 1.5)]
)
def test_no_money_at_all_used_to_mean_no_limit(kept: object, dollars: float | None) -> None:
    assert from_older({"daily_llm_budget_usd": kept}, TERMS)["dollars_a_day"] == dollars


def test_what_the_window_did_not_keep_is_not_made_up() -> None:
    assert from_older({}, TERMS) == {}
