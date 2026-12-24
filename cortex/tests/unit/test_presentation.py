"""The words and drawings every surface shows are composed here, once."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import date, datetime
from itertools import pairwise
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from cortex.libs.schemas.views import MacsView, PickUp, Quieted
from cortex.scripts import generate_view_contracts as states
from cortex.services.presentation import words
from cortex.services.presentation.day import QUESTION, compose_day, compose_days
from cortex.services.presentation.facts import Begin, Facts, Reading, Stay, Stretch
from cortex.services.presentation.findings import DeepestHours, tell_hours
from cortex.services.presentation.focus import FocusFacts, compose_focus
from cortex.services.presentation.hours import day_of, next_morning
from cortex.services.presentation.line import tidy
from cortex.services.presentation.spoken import Silent, Spoken, tell_spoken
from cortex.services.presentation.suggestion import tell
from cortex.services.presentation.words import LOOKED_ON, MINUTE_MS, Calendar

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


@pytest.mark.parametrize(
    ("minutes", "spoken"),
    [
        (0, "a moment ago"), (1, "one minute ago"), (59, "fifty-nine minutes ago"),
        (60, "an hour ago"), (63, "an hour ago"), (74, "an hour ago"), (75, "an hour and a half ago"),
        (104, "an hour and a half ago"), (105, "two hours ago"), (150, "two and a half hours ago"),
        (26 * 60, "twenty-six hours ago"),
    ],
)
def test_how_long_ago_something_was(minutes: int, spoken: str) -> None:
    assert words.ago(minutes * MINUTE_MS + 40_000) == spoken


def test_sentences() -> None:
    assert words.sentence("  the same  error ") == "The same error."
    assert words.sentence("Really?") == "Really?" and words.sentence("") == ""
    assert words.sentence("undone.") == "Undone." and words.sentence("well-known") == "Well-known."
    assert words.sentence("élan, and more") == "Élan, and more."


@pytest.mark.parametrize("name", ["parser.py, line 88", "iTerm", "npm2", "docs/setup", "me@home", "my_file", "写完"])
def test_a_name_keeps_its_first_letter(name: str) -> None:
    assert words.sentence(name) == f"{name}."


def test_lists_and_numbers() -> None:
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


@pytest.mark.parametrize(("hours24", "first"), [(True, "8"), (False, "8 am")])
def test_the_day_says_how_its_hours_are_written(hours24: bool, first: str) -> None:
    """A surface that writes an hour of its own does so in the same way."""

    day = compose_day(states.ORDINARY, Calendar(BERLIN.zone, hours24), rev=1)
    assert (day.hours24, day.table.ticks[0].label) == (hours24, first)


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
    assert view.detail == "Three hours today."


def test_a_past_day_shows_where_cortex_spoke_on_it_and_no_other_day_does() -> None:
    marks = [("book", states.at(9, 0, 21)), ("book", states.at(9, 0))]
    days = compose_days(replace(states.ORDINARY, marks=marks), BERLIN, limit=3).days
    assert [[mark.at for mark in day.table.marks] for day in days] == [
        [states.at(9, 0)], [states.at(9, 0, 21)], [],
    ]


def test_paging_through_the_days() -> None:
    first = compose_days(states.ORDINARY, BERLIN, limit=2)
    second = compose_days(states.ORDINARY, BERLIN, before=first.before, limit=2)
    assert [day.label for day in first.days] == ["Today", "Monday"]
    assert [day.label for day in second.days] == ["Friday", "Thursday"]
    assert first.days[0].table.start % HOUR_MS == second.days[0].table.start % HOUR_MS
    spans = {day.table.end - day.table.start for day in (*first.days, *second.days)}
    assert len(spans) == 1, "all days are drawn on one scale"


# -- the weight of the line --------------------------------------------------


def worked(undivided: float, **changed: Any) -> Facts:
    """Three hours at this Mac, which ended an hour ago, all of them alike."""

    begin, end, five = states.at(9), states.at(12), 5 * MINUTE_MS
    facts = Facts(
        now=states.at(13), macs=(states.BOOK,), stays=[Stay("book", begin, end)],
        readings=[Reading(moment + five, undivided) for moment in range(begin, end, five)],
    )
    return replace(facts, **changed)


def weight_of(facts: Facts) -> tuple[int, ...]:
    (stroke,) = compose_day(facts, BERLIN, rev=1).table.strokes
    return stroke.weight


def test_the_line_is_heavier_where_the_time_was_undivided() -> None:
    assert set(weight_of(worked(1.0))) == {100}
    assert set(weight_of(worked(0.75))) == {50}
    # As usual, divided, and nobody knows: all of them are an even line.
    assert weight_of(worked(0.5)) == ()
    assert weight_of(worked(0.1)) == ()
    assert weight_of(worked(1.0, readings=())) == ()


def test_time_that_nobody_knows_anything_about_makes_it_lighter() -> None:
    known = worked(1.0)
    half = replace(known, readings=known.readings[::2])

    weight = weight_of(half)
    assert 45 <= sum(weight) / len(weight) <= 55 and max(weight) < 70


def test_one_undivided_hour_comes_and_goes_gently() -> None:
    hour = [one for one in worked(1.0).readings if states.at(10) < one.at <= states.at(11)]
    weight = weight_of(worked(1.0, readings=hour))
    steps = [abs(after - before) for before, after in pairwise(weight)]

    assert weight[0] == weight[-1] == 0 and max(weight) == 100
    assert max(steps) <= 45, "no step that looks like a mistake"
    assert weight == tuple(reversed(weight))


def test_a_stay_of_a_few_minutes_is_even() -> None:
    """No whole five minutes by the clock lie in it."""

    begin = states.at(9, 1)
    short = worked(1.0, stays=[Stay("book", begin, begin + 7 * MINUTE_MS)])
    assert weight_of(short) == ()


def test_the_last_quarter_of_an_hour_weighs_nothing_yet() -> None:
    facts = worked(1.0, now=states.at(12))
    weight = weight_of(facts)
    apart = 3 * 60 / (len(weight) - 1)
    ago = [round(180 - n * apart) for n in range(len(weight))]

    assert [w for w, minutes in zip(weight, ago, strict=True) if minutes <= 15] == [0, 0, 0, 0]
    assert all(w == 100 for w, minutes in zip(weight, ago, strict=True) if minutes >= 40)
    # On another day it has settled everywhere.
    (day,) = compose_days(replace(facts, now=states.at(9, day=23)), BERLIN).days
    assert set(day.table.strokes[0].weight) == {100}


def test_no_other_mac_is_told_and_none_is_spoken_for() -> None:
    facts = worked(1.0, macs=(states.BOOK, states.STUDIO))
    elsewhere = replace(facts, stays=[Stay("studio", states.at(9), states.at(12))])

    assert weight_of(facts)
    assert weight_of(elsewhere) == ()


def test_two_stretches_are_underlined_and_told() -> None:
    parts = (
        Stretch(states.at(9, 0), states.at(9, 20), "the same error for 20 minutes"),
        Stretch(states.at(10, 0), states.at(10, 5), "three failed attempts"),
        Stretch(states.at(11, 0), states.at(11, 30), "the same error for 30 minutes"),
        Stretch(states.at(11, 0, 21), states.at(11, 50, 21), "yesterday"),
    )
    table = compose_day(worked(0.5, hard=parts), BERLIN, rev=1).table

    assert [part.text for part in table.underlined] == [
        "the same error for 20 minutes", "the same error for 30 minutes",
    ]
    assert table.spoken == (
        "Three hours of work: 9:00 to 12:00. The same error for 20 minutes, from 9:00 to 9:20."
        " The same error for 30 minutes, from 11:00 to 11:30."
    )


def test_what_was_forgotten_is_not_told_by_its_underline() -> None:
    """Somebody forgets their work from ten on. The stretches may still be there for a moment."""

    facts = worked(
        1.0, pieces=(Stretch(states.at(9, 20), states.at(11, 30)),),
        hard=(
            Stretch(states.at(9, 50), states.at(10, 20), "three failed attempts"),
            Stretch(states.at(11, 0), states.at(11, 45), "the same error for 45 minutes"),
        ),
    )
    left = replace(facts, stays=(Stay("book", states.at(9), states.at(10)),))
    table = compose_day(left, BERLIN, rev=1).table

    assert [(part.start, part.end, part.text) for part in table.underlined] == [
        (states.at(9, 50), states.at(10), "three failed attempts"),
    ]
    assert table.spoken == (
        "One hour of work: 9:00 to 10:00. In one piece from 9:20 to 10:00."
        " Three failed attempts, from 9:50 to 10:00."
    )
    nothing = compose_day(replace(facts, stays=()), BERLIN, rev=1).table
    assert not nothing.underlined and "hard" not in nothing.spoken and "one piece" not in nothing.spoken


def test_a_running_day_has_one_sentence() -> None:
    """In how many pieces it was, and on how many Macs, is in the drawing."""

    now, piece = states.at(12), (Stretch(states.at(10), states.at(12)),)
    here = worked(1.0, now=now, goal="the parser", goal_since=states.at(11), pieces=piece)
    assert compose_day(here, BERLIN, rev=1).detail == "One hour on it, since 11:00."
    two = replace(
        here, goal="", macs=(states.BOOK, states.STUDIO),
        stays=[*here.stays, Stay("studio", states.at(8), states.at(9))],
    )
    view = compose_day(two, BERLIN, rev=1)
    assert (view.title, view.detail) == ("Working since 8:00.", "Four hours today.")


@pytest.mark.parametrize(("minutes", "passed", "title", "detail"), [
    (0, 0, QUESTION, "You stopped yesterday at 18:00."),
    (9, 0, QUESTION, "Working since 9:00."), (9, 30, QUESTION, "On a break since 9:09."),
    (10, 0, "Working since 9:00.", "Ten minutes today."),
    (10, 30, "On a break since 9:10.", "Ten minutes today."),
])
def test_without_a_goal_the_day_asks_for_one_until_there_is_something_to_say(
    minutes: int, passed: int, title: str, detail: str
) -> None:
    begin, before = states.at(9), Stay("book", states.at(17, 0, 21), states.at(18, 0, 21))
    end = begin + minutes * MINUTE_MS
    facts = replace(worked(1.0), now=end + passed * MINUTE_MS, stays=[before, Stay("book", begin, end)])
    view = compose_day(facts, BERLIN, rev=1)
    assert (view.title, view.detail, view.asks) == (title, detail, title == QUESTION)


def test_the_first_day_of_all_says_what_will_come() -> None:
    view = compose_day(replace(worked(1.0), stays=()), BERLIN, rev=1)
    assert (view.title, view.detail) == (QUESTION, "Your day will draw itself here.")


@pytest.mark.parametrize("change", [
    {"goal": "the parser"}, {"hide_words": True}, {"quieted": Quieted(kind="pause", title="Paused")},
    {"quieted": Quieted(kind="day", title="Done for today")},
])
def test_nobody_is_asked_who_could_not_answer_or_has(change: Any) -> None:
    asked = replace(worked(1.0), stays=(), goal="")
    assert compose_day(asked, BERLIN, rev=1).asks
    assert not compose_day(replace(asked, **change), BERLIN, rev=1).asks


def test_an_ended_day_is_told_in_two_facts_at_most() -> None:
    over = Quieted(kind="day", title="Done for today")
    facts = worked(
        1.0, quieted=over,
        pieces=(Stretch(states.at(9), states.at(9, 41)), Stretch(states.at(10), states.at(11, 5))),
        hard=(
            Stretch(states.at(9, 41), states.at(10), "four failed attempts"),
            Stretch(states.at(11, 5), states.at(11, 32), "the same error for 27 minutes"),
        ),
    )

    def told(**changed: Any) -> tuple[str, ...]:
        return compose_day(replace(facts, **changed), BERLIN, rev=1).told

    assert told() == (
        "The longest piece was one hour five, from 10:00.",
        "The same error for 27 minutes, from 11:05.",
    )
    assert told(quieted=None) == () == told(hide_words=True)
    # What is missing is not mentioned.
    short = (Stretch(states.at(9), states.at(9, 39)),)
    assert told(pieces=short, hard=()) == ()


def test_whoever_has_ended_the_day_is_offered_no_more_work() -> None:
    ended = replace(states.ORDINARY, quieted=Quieted(kind="day", title="Done for today"))
    pausing = replace(states.ORDINARY, quieted=Quieted(kind="pause", title="Paused"))
    view, paused = (compose_day(facts, BERLIN, rev=1) for facts in (ended, pausing))
    assert view.pick_up == () and view.continue_from is None
    assert paused.pick_up and paused.continue_from


def test_where_tomorrow_begins_is_offered_when_the_day_is_over() -> None:
    over = Quieted(kind="day", title="Done for today")
    facts = worked(1.0, quieted=over, begin=Begin("file", "parser.py, line 88"))

    def offered(**changed: Any) -> PickUp | None:
        return compose_day(replace(facts, **changed), BERLIN, rev=1).begin

    assert offered() == PickUp(id="file", title="parser.py, line 88", detail="Begin tomorrow here")
    chosen = offered(begin=Begin("file", "parser.py, line 88", chosen=True))
    assert chosen is not None and (chosen.title, chosen.note) == ("parser.py, line 88", "Tomorrow begins here")
    assert offered(quieted=None) is None and offered(hide_words=True) is None


def test_a_goal_from_an_earlier_day_says_when_that_was() -> None:
    before = Stretch(states.at(13, 40, 18), states.at(14, 50, 18))
    facts = worked(1.0, now=states.at(12), goal="the parser", goal_since=states.at(11, 58), goal_before=before)

    def detail(**changed: Any) -> str:
        return compose_day(replace(facts, **changed), BERLIN, rev=1).detail

    assert detail() == "Last on it on Friday, for one hour ten."
    assert detail(stays=()) == "Last on it on Friday, for one hour ten."
    moment = Stretch(before.start, before.start + 9 * MINUTE_MS)
    assert detail(goal_before=moment) == "Just begun.", "hardly worth remembering"


def test_a_finding_says_what_it_rests_on_and_offers_one_thing() -> None:
    found = DeepestHours(9, 11, on=11, of=13)
    told = tell_hours(found, BERLIN)
    assert (told.title, told.text) == (
        "9 to 11 is your deepest time.", "On eleven of the last thirteen working days.",
    )
    assert (told.act, told.label) == ("keep", "Keep it quiet")
    twelve = Calendar(BERLIN.zone, hours24=False)
    assert tell_hours(DeepestHours(22, 24, 10, 10), twelve).title == "10 pm to midnight is your deepest time."
    assert "every one" in tell_hours(DeepestHours(22, 24, 10, 10), twelve).text
    kept, useless = (tell_hours(replace(found, state=state), BERLIN) for state in ("kept", "no better"))
    assert kept.act == useless.act == "let_go"
    assert len({told.id, kept.id, useless.id}) == 3, "each can be put away by itself"

    first = compose_days(states.ORDINARY, BERLIN, limit=2, finding=told)
    assert (first.finding, first.quiet) == (told, None)
    assert compose_days(states.ORDINARY, BERLIN, before=first.before, finding=told).finding is None
    put_away = compose_days(states.ORDINARY, BERLIN, before=first.before, quiet=(9, 11))
    assert (put_away.finding, put_away.quiet) == (None, (9, 11)), "it goes on holding"
    shared = compose_days(
        replace(states.ORDINARY, hide_words=True), BERLIN, finding=kept, quiet=(9, 11)
    )
    assert shared.finding is None and shared.quiet is None


def test_whoever_sees_a_shared_screen_learns_when_and_nothing_else() -> None:
    facts = worked(
        1.0, pieces=(Stretch(states.at(9), states.at(12)),),
        hard=(Stretch(states.at(9), states.at(10), "three failed attempts"),),
    )
    told = compose_day(facts, BERLIN, rev=1).table
    shared = compose_day(replace(facts, hide_words=True), BERLIN, rev=1).table

    assert told.spoken == (
        "Three hours of work: 9:00 to 12:00. In one piece from 9:00 to 12:00."
        " Three failed attempts, from 9:00 to 10:00."
    )
    assert shared.spoken == "Three hours of work: 9:00 to 12:00."
    assert not shared.underlined and not shared.strokes[0].weight


@pytest.mark.parametrize("kind", [None, "quiet", "pause", "day"])
def test_nothing_private_is_in_a_document_that_others_may_see(kind: Any) -> None:
    """It is left out where it is made, so it cannot be drawn by mistake."""

    private = ("parser", "Mac Studio", "MacBook", "arXiv", "three failed")
    title = "Done for today" if kind == "day" else "Paused until 16:32"
    quieted = kind and Quieted(kind=kind, title=title, detail="From Mac Studio.")
    facts = replace(
        states.ORDINARY, quieted=quieted,
        begin=Begin("file", "parser.py, line 88"), recent_goals=("the parser",),
        goal_before=Stretch(states.at(9, 0, 18), states.at(11, 0, 18)),
        pieces=(Stretch(states.at(9), states.at(12)),),
        hard=(Stretch(states.at(9), states.at(10), "three failed attempts"),),
    )
    found = DeepestHours(9, 11, on=11, of=13)

    def everything(facts: Facts) -> str:
        day = compose_day(facts, BERLIN, rev=1)
        days = compose_days(facts, BERLIN, finding=tell_hours(found, BERLIN), quiet=(9, 11))
        return f"{day.model_dump_json()} {days.model_dump_json()}"

    assert any(word in everything(facts) for word in private)
    hidden = replace(facts, hide_words=True)
    said, day = everything(hidden), compose_day(hidden, BERLIN, rev=1)
    assert not [word for word in private if word in said] and "deepest" not in said
    assert day.hide_words and day.table.strokes and len(day.table.lanes) == len(facts.macs)
    if kind in (None, "quiet"):
        assert (day.title, day.detail) == LOOKED_ON and not day.title_is_goal
    else:
        assert day.title == ("Done for today." if kind == "day" else "Paused until 16:32.")


# -- suggestions ------------------------------------------------------------


def test_nothing_is_claimed_that_did_not_happen() -> None:
    views = states.suggestions()
    for name in ("working", "taking back", "uncertain", "proposed"):
        text = f"{views[name].title} {views[name].text}"
        assert "Done" not in text and "Undone" not in text and "Nothing changed" not in text
    assert views["left in place"].title == "Undone, except one tab."
    assert views["uncertain"].main is not None


def test_undo_is_offered_only_while_it_works() -> None:
    """And the time beside it says until when, however long it has been there."""

    now = states.at(15, 28)
    done = tuple(replace(step, state="done") for step in states.STORY.steps)
    story = replace(states.STORY, agreed=True, steps=done, ends=now + 90_000)
    offers = [tell(story, now + after, BERLIN, rev=1) for after in (0, 45_000, 90_000)]
    assert [(view.main is not None, view.note) for view in offers] == [
        (True, "until 15:29"), (True, "until 15:29"), (False, ""),
    ]


def test_the_place_is_shown_whatever_the_suggestion_calls_it() -> None:
    step = states.suggestions()["proposed"].steps[0]
    assert step.where == "docs.python.org"


# -- all of them ------------------------------------------------------------


_QUOTED = {"words", "reply"}
"""What went to Claude, or would, and what came back. It stands there letter for letter."""


def _texts(value: Any) -> list[str]:
    """All that Cortex says in its own words."""

    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for name, item in value.items() if name not in _QUOTED for text in _texts(item)]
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


# -- focus and strain -------------------------------------------------------


def test_the_page_says_what_is_true_now_and_what_makes_it_hard() -> None:
    views = states.focus()
    assert views["with one thing"].title == "With one thing since 14:20."
    assert views["hard going"].text == "The same error for 37 minutes."
    said = views["said so"]
    assert said.hard is not None and said.hard.said
    assert said.hard.text == "Said at 14:32, holds until about 16:30."
    assert views["two are silent"].silent.startswith("Chrome and VS Code aren’t connected")
    assert views["with one thing"].usual_note == "Your usual day, heavier where you stay with one thing."


def test_no_fact_stands_on_the_page_twice() -> None:
    views = states.focus()
    open_ = views["nobody says what is open"]
    assert (open_.title, open_.connect) == ("Chrome doesn’t say what is in it.", "Connect Chrome")
    assert open_.silent == "", "the title says it, and the button belongs to that"
    both = FocusFacts(now=states.at(15), unknown="not told", front="Chrome", silent=("VS Code", "Chrome"))
    view = compose_focus(both, BERLIN, rev=1)
    assert (view.silent, view.connect) == ("", "Connect Chrome"), "the one that the title names"
    said = views["said so"]
    assert said.text == "" and said.hard is not None and "14:32" in said.hard.text
    elsewhere = FocusFacts(
        now=states.at(15), unknown="not told", front="Safari", silent=("Chrome",)
    )
    assert compose_focus(elsewhere, BERLIN, rev=1).silent.startswith("Chrome isn’t connected")


def test_nobody_is_called_focused_divided_or_stressed() -> None:
    about_a_mind = re.compile(
        r"\b(focus(ed)?|distract\w*|divided|stress\w*|tired|productive|attention|concentrat\w*)\b",
        re.IGNORECASE,
    )
    for name, view in states.focus().items():
        for text in _texts(view.model_dump(mode="json")):
            assert not about_a_mind.search(text), (name, text)


def test_switched_off_leaves_nothing_but_the_word_for_it() -> None:
    off = states.focus()["switched off"]
    assert off.title == "Switched off." and not off.on
    assert (off.usual, off.finding, off.hard, off.look, off.usual_note) == (None, None, None, None, "")


def test_the_usual_day_is_one_line_with_a_gap_where_they_are_away() -> None:
    table = states.focus()["with one thing"].usual
    assert table is not None and [lane.label for lane in table.lanes] == [""]
    clock = [(BERLIN.clock(stroke.start), BERLIN.clock(stroke.end)) for stroke in table.strokes]
    assert clock == [("8:30", "12:30"), ("13:30", "18:00")]
    for stroke in table.strokes:
        assert len(stroke.weight) == (stroke.end - stroke.start) // (30 * MINUTE_MS) + 1
    assert max(table.strokes[0].weight) > 50 and table.now is None
    assert table.spoken == (
        "On a usual day you work from 8:30 to 12:30 and 13:30 to 18:00."
        " You stay with one thing most around 10:30."
    )
    empty = states.focus()["nothing yet"].usual
    assert empty is not None and not empty.strokes and empty.lanes


def test_a_usual_night_goes_on_after_midnight() -> None:
    late = [(22 * 60, 0.7), (22 * 60 + 30, 0.7), (23 * 60, 0.8), (23 * 60 + 30, 0.9), (0, 0.6), (30, 0.5)]
    table = compose_focus(FocusFacts(now=states.at(12), usual=late), BERLIN, rev=1).usual
    assert table is not None
    (stroke,) = table.strokes
    assert (BERLIN.clock(stroke.start), BERLIN.clock(stroke.end)) == ("22:00", "1:00")
    assert table.end >= stroke.end
    assert [tick.label for tick in table.ticks] == ["8", "12", "16", "20", "0"]


def test_a_press_on_the_line_finds_the_fact_first() -> None:
    parts = compose_day(states.ORDINARY, BERLIN, rev=1).table.parts
    assert [part.said for part in parts if part.told] == [
        "8:41 to 9:08, the same error for 27 minutes.",
        "9:14 to 10:08, in one piece.", "14:20 to 15:27, in one piece.",
    ]
    assert [[word.word for word in part.words] for part in parts if part.told] == [
        ["easy"], ["not one thing", "hard"], ["not one thing", "hard"],
    ]
    hours = [part for part in parts if not part.told]
    assert hours and all(part.words[0].word == "hard" for part in hours)
    here = compose_day(states.ORDINARY, BERLIN, rev=1).table
    lanes = {n for n, lane in enumerate(here.lanes) if lane.here}
    assert len(hours) == len([stroke for stroke in here.strokes if stroke.lane in lanes])
    assert not compose_day(replace(states.ORDINARY, hide_words=True), BERLIN, rev=1).table.parts
    assert not any(day.table.parts for day in compose_day(states.ORDINARY, BERLIN, rev=1).week)
    assert compose_days(states.ORDINARY, BERLIN, limit=1).days[0].table.parts == parts


def test_the_camera_row_says_what_stands_in_the_way_and_when_it_looked() -> None:
    look = {name: view.look for name, view in states.focus().items() if view.look is not None}
    assert look["nothing yet"].note == "macOS will ask you first."
    assert look["the camera is forbidden"].allow == "Open System Settings"
    assert look["it has looked"].note == "It has looked twice today, last at 14:20."
    assert [camera.chosen for camera in look["two cameras"].cameras] == [True, False]
    assert not look["with one thing"].cameras, "one camera is no choice"
    [other] = look["a camera to be chosen"].cameras
    assert (other.name, other.chosen) == ("Studio Display Camera", False), "nobody has chosen it yet"
    assert not look["no camera"].there and look["no camera"].note == "This Mac has no camera."
    assert all(row.there for name, row in look.items() if name != "no camera")


# -- what became of what was said -------------------------------------------


@pytest.mark.parametrize(
    ("times", "taken", "said"),
    [
        (0, 0, ""),
        (1, 0, "Cortex spoke once, and you let it pass."),
        (1, 1, "Cortex spoke once, and you took it up."),
        (2, 1, "Cortex spoke twice, and you took it up once."),
        (9, 0, "Cortex spoke nine times. You took none of it up."),
        (11, 6, "Cortex spoke eleven times, and you took it up six times."),
        (4, 4, "Cortex spoke four times, and you took it up each time."),
    ],
)
def test_what_came_of_four_weeks_is_a_fact(times: int, taken: int, said: str) -> None:
    view = tell_spoken(Spoken(times, taken), states.at(12), BERLIN, rev=1)
    assert view.text == (said and f"In the last four weeks {said}")


def test_a_silence_says_until_when_and_why_and_can_be_ended() -> None:
    now = states.at(15)
    for day, until in ((22, "later today"), (23, "tomorrow"), (25, "Friday"), (31, "31 December")):
        spoken = Spoken(3, 0, (Silent("adrift", states.at(18, day=day), 3),))
        (silence,) = tell_spoken(spoken, now, BERLIN, rev=1).silent
        assert silence.line == f"Silent until {until}. You let it pass three times in a row."
        assert (silence.reason, silence.label) == ("adrift", "Speak again")


@pytest.mark.parametrize("name", sorted(states.macs()))
def test_the_person_is_at_one_of_their_macs(name: str) -> None:
    view = states.macs()[name]
    assert isinstance(view, MacsView)
    used = [mac for mac in view.macs if mac.in_use]
    assert len(used) == 1 and used[0].here is (name != "used elsewhere")
