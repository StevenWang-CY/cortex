"""What somebody chose holds at once, and still holds after a restart and an update."""

from __future__ import annotations

from typing import Any

import pytest

from cortex.libs.config import settings
from cortex.libs.config.settings import CortexConfig
from cortex.libs.schemas.settings import Chosen
from cortex.services.keeping.record import Record
from cortex.services.keeping.settings import (
    NO_SUCH,
    OTHER_TERMS,
    Settings,
    claude_as_chosen,
    from_config,
    from_older,
)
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


async def test_what_was_so_before_is_no_change(shelf: Shelf) -> None:
    world = await begin(shelf)
    await world.settings.change({"verbose": False})
    assert (world.heard, world.settings.nothing_chosen) == ([], False)


@pytest.mark.parametrize(("switch", "answer"), [(True, "every"), (False, "never")])
async def test_a_window_with_one_switch_for_breaks_gives_one_of_three_answers(
    shelf: Shelf, switch: bool, answer: str
) -> None:
    """Off is what nobody chose: then it is now and then, and that is neither of the two."""

    world = await begin(shelf)
    assert (world.settings.now.offer_breaks, world.settings.now.breaks) == ("now and then", False)
    assert await world.settings.change({"breaks": switch}) == {}
    assert (world.settings.now.offer_breaks, world.settings.now.breaks) == (answer, switch)
    assert (await begin(shelf)).settings.now == world.settings.now
    assert await world.settings.change({"offer_breaks": "now and then"}) == {}
    assert not world.settings.now.breaks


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
        ("verbose", "perhaps"), ("breaks", "perhaps"), ("offer_breaks", "sometimes"),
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


def test_claude_is_asked_as_it_was_chosen_and_the_configuration_stays_as_it_is() -> None:
    config = CortexConfig()
    before = config.model_copy(deep=True)
    chosen = Chosen(claude=True, claude_terms=TERMS, claude_through="bedrock", dollars_a_day=None)
    now = claude_as_chosen(chosen, config.llm)
    assert now.privacy.external_transport_enabled
    assert (now.provider, now.daily_cost_budget_usd) == ("bedrock", None)
    assert now.model_default == config.llm.model_default, "nobody chooses that"
    off = claude_as_chosen(chosen.model_copy(update={"claude": False}), now)
    assert (off.privacy.planner_mode, off.privacy.consent_revision) == ("no_llm", "")
    assert not off.privacy.external_transport_enabled
    assert config == before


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
