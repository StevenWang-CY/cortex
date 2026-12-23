"""What somebody chose holds at once, and still holds after a restart and an update."""

from __future__ import annotations

from typing import Any

import pytest

from cortex.libs.config.settings import CortexConfig
from cortex.libs.schemas.settings import Chosen
from cortex.services.keeping.record import Record
from cortex.services.keeping.settings import (
    NO_SUCH,
    OTHER_TERMS,
    Settings,
    from_config,
    from_older,
    into_config,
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
    assert await world.settings.change({"breaks": True, "break_after_minutes": 90}) == {}
    assert (world.settings.now.breaks, world.settings.now.break_after_minutes) == (True, 90)
    assert world.heard == [{"breaks", "break_after_minutes"}]
    again = await begin(shelf)
    assert again.settings.now == world.settings.now
    assert (again.settings.nothing_chosen, again.heard) == (False, [{"breaks", "break_after_minutes"}])


async def test_what_was_so_before_is_no_change(shelf: Shelf) -> None:
    world = await begin(shelf)
    await world.settings.change({"breaks": False})
    assert (world.heard, world.settings.nothing_chosen) == ([], False)


async def test_what_nobody_chose_follows_the_configuration(shelf: Shelf) -> None:
    world = await begin(shelf)
    await world.settings.change({"breaks": True})
    later = World(shelf)
    later.config.intervention.max_interventions_per_hour = 3
    later.settings = Settings(shelf, later.config, later.heard.append)
    await later.settings.load()
    assert (later.settings.now.suggestions_an_hour, later.settings.now.breaks) == (3, True)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("break_after_minutes", 5), ("dollars_a_day", 0), ("dollars_a_day", float("nan")),
        ("execution_mode", "research_autonomous"), ("keyboard_and_mouse", "perhaps"),
        ("verbose", "perhaps"),
    ],
)  # fmt: skip
async def test_what_cannot_hold_is_refused_by_name_and_the_rest_holds(
    shelf: Shelf, name: str, value: object
) -> None:
    world = await begin(shelf)
    refused = await world.settings.change({name: value, "breaks": True})
    assert list(refused) == [name] and refused[name]
    assert world.settings.now == Chosen(breaks=True)
    assert (await begin(shelf)).settings.now == Chosen(breaks=True)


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


async def test_an_update_of_the_terms_switches_claude_off(shelf: Shelf) -> None:
    world = await begin(shelf)
    await world.settings.change({"claude": True, "claude_terms": TERMS})
    later = World(shelf)
    later.config.llm.privacy.__dict__["required_consent_revision"] = "context-disclosure-v2"
    later.settings = Settings(shelf, later.config, later.heard.append)
    await later.settings.load()
    assert not later.settings.now.claude


async def test_a_change_that_cannot_be_written_down_still_holds_and_is_known(shelf: Shelf) -> None:
    world = await begin(shelf)
    shelf.broken = True
    assert await world.settings.change({"breaks": True}) == {}
    assert (world.settings.now.breaks, world.settings.written) == (True, False)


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


def test_every_part_that_reads_the_configuration_finds_what_was_chosen() -> None:
    chosen = Chosen(
        execution_mode="suggest_only", suggestions_an_hour=None, cooldown_seconds=5, breaks=True,
        break_after_minutes=90, claude=True, claude_terms=TERMS, claude_through="direct",
        dollars_a_day=None,
    )  # fmt: skip
    config = CortexConfig()
    into_config(chosen, config)
    assert config.llm.privacy.external_transport_enabled
    # These are not in the configuration, so nobody could look for them there.
    apart = {"suggestions", "quiet_hours", "keyboard_and_mouse", "new_tab_page", "verbose"}
    assert from_config(config).model_dump(exclude=apart) == chosen.model_dump(exclude=apart)
    into_config(Chosen(), config)
    assert not config.llm.privacy.external_transport_enabled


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
        keyboard_and_mouse=False, suggestions=False, cooldown_seconds=120,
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
