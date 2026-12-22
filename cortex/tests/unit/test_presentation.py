"""The words and drawings every surface shows are composed here, once."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from cortex.scripts import generate_view_contracts as states
from cortex.services.presentation import words
from cortex.services.presentation.day import (
    Stay,
    compose_day,
    compose_days,
    day_of,
    next_morning,
    tidy,
)
from cortex.services.presentation.suggestion import tell
from cortex.services.presentation.words import MINUTE_MS, Calendar

BERLIN = Calendar(ZoneInfo("Europe/Berlin"))
HOUR_MS = 60 * MINUTE_MS


# -- words ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("minutes", "spoken", "short"),
    [
        (0, "less than a minute", "0 min"), (1, "one minute", "1 min"),
        (12, "twelve minutes", "12 min"), (45, "forty-five minutes", "45 min"),
        (60, "one hour", "1 h 00"), (80, "one hour twenty", "1 h 20"),
        (125, "two hours five", "2 h 05"), (-5, "less than a minute", "0 min"),
    ],
)
def test_durations(minutes: int, spoken: str, short: str) -> None:
    assert words.duration(minutes * MINUTE_MS) == spoken
    assert words.short_duration(minutes * MINUTE_MS) == short


def test_sentences() -> None:
    assert words.sentence("  the same  error ") == "The same error."
    assert words.sentence("Really?") == "Really?" and words.sentence("") == ""
    assert words.listed(["a"]) == "a" and words.listed(["a", "b", "c"]) == "a, b and c"
    assert words.count(1, "tab") == "one tab" and words.count(120, "tab") == "120 tabs"


def test_times_the_way_this_person_reads_them() -> None:
    at = int(datetime(2026, 12, 22, 14, 2, tzinfo=BERLIN.zone).timestamp() * 1000)
    twelve = Calendar(BERLIN.zone, hours24=False)
    assert (BERLIN.clock(at), BERLIN.hour(at)) == ("14:02", "14")
    assert (twelve.clock(at), twelve.hour(at)) == ("2:02 pm", "2 pm")
    assert twelve.clock(at - 14 * HOUR_MS) == "12:02 am"
    assert BERLIN.when(at, at) == "at 14:02"
    assert BERLIN.when(at, at + 24 * HOUR_MS) == "yesterday at 14:02"
    assert BERLIN.when(at, at + 72 * HOUR_MS) == "on Tuesday at 14:02"
    assert BERLIN.when(at, at + 400 * HOUR_MS) == "on 22 Dec"


# -- days -------------------------------------------------------------------


def test_working_past_midnight_is_still_today() -> None:
    late = int(datetime(2026, 12, 23, 2, 30, tzinfo=BERLIN.zone).timestamp() * 1000)
    assert day_of(late, BERLIN) == date(2026, 12, 22)
    assert next_morning(late, BERLIN) - late == 90 * MINUTE_MS


def test_the_morning_after_the_clocks_change() -> None:
    """On 28 March 2027 the night in Berlin is an hour short."""

    evening = int(datetime(2027, 3, 27, 22, 0, tzinfo=BERLIN.zone).timestamp() * 1000)
    assert next_morning(evening, BERLIN) - evening == 5 * HOUR_MS


def test_one_person_is_in_one_place() -> None:
    a, b = "a", "b"
    m = MINUTE_MS
    assert tidy([Stay(a, 0, 10 * m), Stay(a, 10 * m, 20 * m)]) == [Stay(a, 0, 20 * m)]
    assert tidy([Stay(a, 0, 10 * m), Stay(b, 8 * m, 20 * m)]) == [Stay(a, 0, 8 * m), Stay(b, 8 * m, 20 * m)]
    assert tidy([Stay(a, 0, 30 * m), Stay(b, 8 * m, 9 * m)]) == [Stay(a, 0, 30 * m)]
    assert tidy([Stay(a, 0, m - 1), Stay(a, 90 * m, 80 * m)]) == []


def test_totals_never_count_a_minute_twice() -> None:
    at = states.at
    stays = [Stay("book", at(9), at(11)), Stay("studio", at(10), at(12))]
    view = compose_day(replace(states.ORDINARY, stays=stays, goal=""), BERLIN, rev=1)
    assert view.detail == "3 h 00 today, on two Macs."


def test_paging_through_the_days() -> None:
    first = compose_days(states.ORDINARY, BERLIN, limit=2)
    second = compose_days(states.ORDINARY, BERLIN, before=first.before, limit=2)
    assert [day.label for day in first.days] == ["Today", "Monday"]
    assert [day.label for day in second.days] == ["Friday", "Thursday"]
    assert first.days[0].table.start % HOUR_MS == second.days[0].table.start % HOUR_MS
    spans = {day.table.end - day.table.start for day in (*first.days, *second.days)}
    assert len(spans) == 1, "all days are drawn on one scale"


# -- suggestions ------------------------------------------------------------


def test_nothing_is_claimed_that_did_not_happen() -> None:
    views = states.suggestions()
    for name in ("working", "taking back", "uncertain", "proposed"):
        text = f"{views[name].title} {views[name].text}"
        assert "Done" not in text and "Undone" not in text and "Nothing changed" not in text
    assert views["left in place"].title == "Undone, except one tab."
    assert views["uncertain"].main is not None


def test_undo_is_offered_only_while_it_works() -> None:
    now = states.at(15, 28)
    done = tuple(replace(step, state="done") for step in states.STORY.steps)
    story = replace(states.STORY, agreed=True, steps=done, ends=now + 90_000)
    offers = [(tell(story, now + after, rev=1).main, tell(story, now + after, rev=1).note)
              for after in (0, 45_000, 90_000)]
    assert [note for _, note in offers] == ["for one more minute", "for a few more seconds", ""]
    assert [main is not None for main, _ in offers] == [True, True, False]


def test_the_place_is_shown_whatever_the_suggestion_calls_it() -> None:
    step = states.suggestions()["one step"].steps[0]
    assert step.where == "docs.python.org"


# -- all of them ------------------------------------------------------------


def _texts(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in _texts(item)]
    return [text for item in value for text in _texts(item)] if isinstance(value, list) else []


def test_the_contracts_are_up_to_date() -> None:
    for path, text in states.outputs().items():
        assert path.read_text(encoding="utf-8") == text, f"{path.name}: run generate_view_contracts"


def test_one_highlight_and_one_voice() -> None:
    documents = json.loads(states.outputs()[states.CONTRACTS / "views.json"])
    forbidden = re.compile(
        r"\b(interventions?|daemon|devices?|peers?|nodes?|LLM|overwhelm\w*|stress\w*|strain\w*"
        r"|successfully|oops|error code)\b|!$",
        re.IGNORECASE,
    )
    for group, views in documents.items():
        for name, view in views.items():
            marked = [c for c in (view.get("main"), *(view.get("asides") or [])) if c and c["marked"]]
            assert len(marked) <= 1, f"{group}/{name}"
            for text in _texts(view):
                assert not forbidden.search(text), f"{group}/{name}: {text}"
                assert "  " not in text and " ." not in text, f"{group}/{name}: {text}"
