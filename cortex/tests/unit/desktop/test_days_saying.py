"""What the place "Days" says where something is missing: one reason, the one that helps most."""

from __future__ import annotations

from itertools import product

import pytest

from cortex.apps.desktop_shell.views.days.saying import (
    NOTHING,
    Away,
    Why,
    about_a_day,
    about_days,
    away_while,
)

STOPPED = Away("Cortex isn’t running on this Mac.", "What it has kept is safe.", can_start=True)
STARTING = Away("Starting Cortex.", "This takes a few seconds.", can_start=False)


def days(away: Away | None = None, **so: bool) -> Why:
    usual = {"any_days": True, "more": False, "missing": False, "long": False, "in_vain": False}
    return about_days(away, **{**usual, **so})


def a_day(away: Away | None = None, **so: bool) -> Why:
    usual = {"watched": False, "told": False, "failed": False, "long": False, "in_vain": False}
    return about_a_day(away, **{**usual, **so})


def test_nothing_is_said_when_nothing_is_missing_or_it_may_come_at_once() -> None:
    assert days() == days(missing=True) == days(more=True) == days(any_days=False, missing=True) == NOTHING
    assert a_day() == a_day(told=True) == NOTHING


def test_that_there_is_nothing_is_said_only_when_somebody_has_said_so() -> None:
    assert days(any_days=False).title == "Nothing yet."
    for why in (
        days(any_days=False, missing=True), days(any_days=False, missing=True, long=True),
        days(any_days=False, missing=True, in_vain=True),
    ):
        assert why.title != "Nothing yet."


def test_a_wait_is_said_while_it_lasts_and_what_was_pressed_stays() -> None:
    for why in (days(missing=True, long=True), days(missing=True, long=True, in_vain=True), a_day(long=True, failed=True)):
        assert why.title == "One moment." and why.waits
    assert days(long=True) == NOTHING, "only that there might be newer ones is not worth a word"


def test_whoever_waits_in_vain_can_try_again() -> None:
    for why in (days(in_vain=True), a_day(in_vain=True)):
        assert why.title == "Cortex didn’t answer." and why.act == "Try again"
    assert a_day(failed=True).act == "Try again"


def test_cortex_can_be_started_when_it_has_stopped_and_at_no_other_time() -> None:
    assert away_while("running") is None
    found = [away_while("starting"), away_while("stopping"), away_while("stopped")]
    assert [away.act for away in found if away] == ["", "", "Start Cortex"]
    failed = away_while("stopped", "Cortex didn’t start.", "Its folder cannot be written.")
    assert failed == Away("Cortex didn’t start.", "Its folder cannot be written.", can_start=True)


def test_while_cortex_is_away_that_is_the_reason() -> None:
    assert days(STOPPED, any_days=False) == Why(STOPPED.title, STOPPED.text, "Start Cortex")
    assert days(STARTING, any_days=False, missing=True, long=True) == Why(STARTING.title, STARTING.text)
    assert days(STOPPED, more=True) == Why(
        "There are earlier days.", "They come as soon as Cortex runs.", "Start Cortex"
    )
    assert days(STOPPED) == NOTHING, "all of them are there"
    assert a_day(STOPPED, failed=True).title == STOPPED.title and a_day(STOPPED, told=True) == NOTHING


@pytest.mark.parametrize("away", [None, STOPPED, STARTING])
def test_while_others_look_on_nothing_else_is_said_of_a_day(away: Away | None) -> None:
    names = ("told", "failed", "long", "in_vain")
    said = {a_day(away, watched=True, **dict(zip(names, so, strict=True))) for so in product((False, True), repeat=4)}
    assert said == {Why("Others may see this screen.", "What you were on is back once you are by yourself again.")}
