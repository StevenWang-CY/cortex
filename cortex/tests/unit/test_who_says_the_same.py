"""How ``cortex/tests/together`` finds out that one surface says something else than the others.

Here every surface is made up, from a document of the contract. So whatever it finds has been planted.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from cortex.libs.schemas.views import DayView, SuggestionView
from cortex.tests.together.beside import Page
from cortex.tests.together.said import Moment, differences

VIEWS = json.loads((Path(__file__).resolve().parents[3] / "contracts/views.json").read_text())
CARD = SuggestionView.model_validate(VIEWS["suggestion"]["proposed"])


def moment(state: str = "one Mac", card: SuggestionView | None = None) -> Moment:
    """All of them say what they should."""

    day = DayView.model_validate(VIEWS["day"][state])
    held = day.quieted is not None and day.quieted.kind != "quiet"
    told = (day.title, day.detail, *day.told)
    said = () if card is None else _on_a_card(card)
    pages = {
        name: Page(words, (), "The line, read out.", held, held)
        for name, words in {"newtab": told, "popup": said or told, "panel": said or told}.items()
    }
    return Moment(
        "9:26", "a step", day, card,
        {
            "window": told, "card": said, "request": (), "menu": told,
            **{name: page.words for name, page in pages.items()},
        },
        pages, (" ".join(told[:2]),), (), "Cortex",
    )  # fmt: skip


def _on_a_card(view: SuggestionView) -> tuple[str, ...]:
    choices = [choice.label for choice in (view.main, *view.asides) if choice is not None]
    return (view.title, view.text, *(step.text for step in view.steps), *choices)


def says(there: Moment, name: str, words: tuple[str, ...]) -> Moment:
    return replace(there, places={**there.places, name: words})


@pytest.mark.parametrize("state", ["one Mac", "paused", "day ended", "on a break", "no goal"])
def test_if_all_say_the_same_there_is_nothing_to_find(state: str) -> None:
    assert list(differences(moment(state))) == []
    assert list(differences(moment(state, CARD))) == []


@pytest.mark.parametrize("name", ["window", "menu", "newtab", "popup", "panel"])
def test_one_that_is_behind_the_others_is_named(name: str) -> None:
    there = moment()
    [found] = differences(says(there, name, (there.day.title, "One hour ago on it.")))
    assert found.startswith(f"{name} lacks {there.day.detail!r}")


def test_one_that_shows_nothing_at_all_is_found() -> None:
    """But a window may be closed."""

    assert len(list(differences(says(moment(), "panel", ())))) == 2
    assert list(differences(says(moment(), "window", ()))) == []


@pytest.mark.parametrize("name", ["card", "popup", "panel"])
def test_a_button_that_is_not_everywhere_is_found(name: str) -> None:
    there = moment(card=CARD)
    [found] = differences(says(there, name, there.places[name][:-1]))
    assert found.startswith(f"{name} lacks {there.places[name][-1]!r}")


@pytest.mark.parametrize(("planted", "found"), [
    ({"places": {"card": ("Undone.",)}}, "there is a card, and nothing to say"),
    ({"places": {"panel": ("Working…",)}}, "panel still waits"),
    ({"boxes": ("warning: no",)}, "the editor shows a box"),
])
def test_whatever_should_not_be_there_is_found(planted: dict[str, Any], found: str) -> None:
    there = moment()
    if places := planted.pop("places", None):
        planted["places"] = {**there.places, **{k: (*there.places[k], *v) for k, v in places.items()}}
    assert [one for one in differences(replace(there, **planted)) if one.startswith(found)]


def test_a_pause_is_drawn_everywhere_or_nowhere() -> None:
    there = moment("paused")
    late = there.pages["newtab"]._replace(marker_is_parted=False, mark_is_parted=False)
    found = list(differences(replace(there, pages={**there.pages, "newtab": late})))
    assert found == [
        "newtab: the marker on the line is not parted", "newtab: the mark of the app is not parted"
    ]  # fmt: skip


def test_the_line_is_read_out_in_one_way() -> None:
    there = moment()
    other = there.pages["panel"]._replace(line="Another line.")
    [found] = differences(replace(there, pages={**there.pages, "panel": other}))
    assert found.startswith("the line is read out in several ways")
