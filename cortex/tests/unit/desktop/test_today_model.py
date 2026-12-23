"""What there is to say about today, whatever was told and however late. No Qt in here."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from cortex.apps.desktop_shell.views.today.model import QUESTION, STOPS_WITHIN_MS, Latest, Sight
from cortex.libs.schemas.views import DayView, Quieted
from cortex.link.shared import Pause
from cortex.scripts.desktop_scenes import documents
from cortex.services.presentation.quieted import tell_quiet
from cortex.services.presentation.words import LOOKED_ON, Calendar

ZONE = ZoneInfo("Europe/Berlin")
CALENDAR = Calendar(ZONE)


def at(hour: int, minute: int = 0, day: int = 22) -> int:
    return int(datetime(2026, 12, day, hour, minute, tzinfo=ZONE).timestamp() * 1000)


NOW, MORNING = at(15, 28), at(9, 12, day=23)


def day(state: str = "two Macs", **other: Any) -> DayView:
    return DayView.model_validate(documents("day")[state]).model_copy(update=other)


def sight(view: DayView | None = None, running: Any = "running", now: int = NOW) -> Sight:
    latest = Latest()
    latest.hear_running(running, now)
    if view is not None:
        latest.hear_day(view)
    return latest.sight(now, CALENDAR)


# -- in every state of the contract -----------------------------------------


def test_a_goal_is_the_first_line_and_can_be_written_over() -> None:
    seen = sight(day())
    assert (seen.title, seen.goal) == ("finish the failing parser test",) * 2
    assert seen.detail == day().detail and not seen.still and seen.hears_goals
    assert (seen.main, seen.last) == ("pause", "end")
    assert seen.recent_goals == ("write chapter two", "answer the reviewers"), "without the present one"


def test_without_a_goal_there_is_room_for_one_and_the_words_are_all_still_there() -> None:
    view = day("no goal")
    seen = sight(view)
    assert seen.goal == "" and (seen.title, seen.detail) == (view.title, view.detail)
    assert "finish the failing parser test" in seen.recent_goals


@pytest.mark.parametrize(("state", "last"), [("paused", "end"), ("day ended", "quit")])
def test_while_cortex_is_held_nobody_sets_a_goal_and_the_way_back_is_offered(state: str, last: str) -> None:
    """A pause keeps nobody from going home. Only when the day is over there is nothing to end."""

    view = day(state)
    seen = sight(view, now=view.table.now or 0)
    assert seen.still and seen.goal is None and (seen.main, seen.last) == ("resume", last)
    assert (seen.title, seen.detail) == (view.title, view.detail)
    assert seen.hears_goals, "whoever has begun before the pause may finish"


def test_quiet_is_no_pause_and_is_said_after_everything_else() -> None:
    view = day("quiet")
    seen = sight(view)
    assert not seen.still and (seen.main, seen.last) == ("pause", "end") and seen.goal == view.title
    assert seen.detail == f"{view.detail} No suggestions until 15:45."


def test_what_the_day_was_like_is_passed_on() -> None:
    view = day("day ended")
    seen = sight(view, now=view.table.now or 0)
    assert len(seen.told) == 2 and seen.told == view.told and seen.begin == view.begin


def test_all_rows_and_the_mac_they_come_from_are_passed_on() -> None:
    assert sight(day()).rows == day().pick_up and sight(day()).continue_from == "Mac Studio"
    assert sight(day("one Mac")).continue_from == ""


# -- while somebody else may see the screen ---------------------------------


def test_whoever_misses_the_words_is_told_why_they_are_not_there() -> None:
    """Every call does this. The document has nothing in it any more that is only theirs."""

    view = day("screen shared")
    seen = sight(view)
    assert (seen.title, seen.detail) == LOOKED_ON and seen.table == view.table
    assert seen.goal is None and not seen.hears_goals, "others would read it while it is written"
    assert (seen.main, seen.last) == ("pause", "end"), "that can still be pressed"


def test_during_a_pause_that_is_said_first_and_then_why_the_rest_is_missing() -> None:
    until = Quieted(kind="pause", until=at(16, 32), title="Paused until 16:32")
    seen = sight(day("screen shared", title="Paused until 16:32.", detail="", quieted=until))
    assert (seen.title, seen.detail) == ("Paused until 16:32.", " ".join(LOOKED_ON))
    assert seen.still and not seen.hears_goals


def test_quiet_goes_on_while_others_look_on() -> None:
    quiet = Quieted(kind="quiet", until=at(15, 45), title="No suggestions until 15:45")
    assert sight(day("screen shared", quieted=quiet)).detail == f"{LOOKED_ON[1]} No suggestions until 15:45."


# -- without Cortex ---------------------------------------------------------


@pytest.mark.parametrize(
    ("running", "title", "main", "last"),
    [
        ("starting", "Starting Cortex.", None, None), ("stopping", "Stopping Cortex.", None, None),
        ("stopped", "Cortex isn’t running on this Mac.", "start", "quit"),
    ],
)
def test_what_cortex_cannot_say_itself_is_said_for_it(
    running: str, title: str, main: str | None, last: str | None
) -> None:
    for view in (None, day(), day("paused")):
        seen = sight(view, running)
        assert (seen.title, seen.main, seen.last) == (title, main, last) and seen.detail
        assert seen.goal is None and not seen.rows and not seen.told
        assert not seen.hears_goals, "nobody would"
        assert seen.still, "nothing is measured"


def test_why_it_did_not_start_is_said_in_the_words_of_whoever_tried() -> None:
    latest = Latest()
    latest.hear_running("stopped", NOW, "Cortex didn’t start.", "Another one is running.")
    seen = latest.sight(NOW, CALENDAR)
    assert (seen.title, seen.detail) == ("Cortex didn’t start.", "Another one is running.")
    assert (seen.main, seen.last) == ("start", "quit"), "and it can be tried again"
    latest.hear_running("starting", NOW)
    assert latest.sight(NOW, CALENDAR).title == "Starting Cortex."
    latest.hear_running("stopped", NOW)
    assert latest.sight(NOW, CALENDAR).title == "Cortex isn’t running on this Mac.", "that was the last time"


def test_a_cortex_that_does_not_stop_can_be_left_all_the_same() -> None:
    latest = Latest()
    latest.hear_running("stopping", NOW)
    just_before, too_long = NOW + STOPS_WITHIN_MS - 1, NOW + STOPS_WITHIN_MS
    assert latest.is_leaving(just_before) and latest.sight(just_before, CALENDAR).last is None
    seen = latest.sight(too_long, CALENDAR)
    assert not latest.is_leaving(too_long) and seen.title == "Cortex may still be running."
    assert (seen.main, seen.last) == (None, "quit")
    latest.hear_running("stopping", too_long)
    assert latest.is_leaving(too_long + 1), "whoever tries again waits again"
    assert latest.sight(too_long + 1, CALENDAR).title == "Stopping Cortex."
    latest.hear_running("running", too_long)
    assert not latest.is_leaving(too_long)


def test_whoever_stops_it_may_know_sooner_that_it_has_not_worked() -> None:
    latest = Latest()
    latest.hear_running("stopping", NOW, "Cortex may still be running.", "It still answers.")
    seen = latest.sight(NOW, CALENDAR)
    assert (seen.title, seen.detail) == ("Cortex may still be running.", "It still answers.")
    assert not latest.is_leaving(NOW) and (seen.main, seen.last) == (None, "quit")


def test_the_day_so_far_stays_to_be_seen_without_claiming_to_know_where_it_stands() -> None:
    seen = sight(day(), "stopped")
    assert seen.table is not None and seen.table.now is None
    assert seen.table.strokes == day().table.strokes and seen.day == day().day
    assert sight(day(), "stopped", now=at(9, day=23)).table is None, "that was yesterday"


def test_until_the_first_document_it_is_starting() -> None:
    """The line is open, and nothing has been said yet."""

    assert sight(None).title == "Starting Cortex."


# -- late, twice, and from before -------------------------------------------


def test_an_older_document_changes_nothing() -> None:
    latest = Latest()
    latest.hear_running("running", NOW)
    latest.hear_day(day(rev=7, title="the newer one"))
    latest.hear_day(day(rev=6, title="the older one"))
    assert latest.sight(NOW, CALENDAR).title == "the newer one"
    latest.hear_day(day(rev=8, title="the newest one"))
    assert latest.sight(NOW, CALENDAR).title == "the newest one"


@pytest.mark.parametrize("again", ["running", "stopping"])
def test_a_cortex_that_was_never_away_goes_on_counting(again: Any) -> None:
    latest = Latest()
    latest.hear_running("running", NOW)
    latest.hear_day(day(rev=7, title="the newer one"))
    latest.hear_running(again, NOW)
    latest.hear_day(day(rev=6, title="the older one"))
    latest.hear_running("running", NOW)
    assert latest.sight(NOW, CALENDAR).title == "the newer one"


@pytest.mark.parametrize("away", ["starting", "stopped"])
def test_a_cortex_that_was_away_counts_from_the_beginning(away: Any) -> None:
    latest = Latest()
    latest.hear_running("running", NOW)
    latest.hear_day(day(rev=700))
    latest.hear_running(away, NOW)
    latest.hear_running("running", NOW)
    latest.hear_day(day(rev=1, title="after the restart"))
    assert latest.sight(NOW, CALENDAR).title == "after the restart"


def test_the_marker_goes_on_while_nobody_says_anything() -> None:
    """Nothing is told during a break. Whoever is back from lunch is not still at twelve."""

    assert (table := sight(day(), now=at(16, 40)).table) is not None and table.now == at(16, 40)
    assert (table := sight(day(), now=at(18, 30)).table) is not None and table.now is None, "beyond the last hour"


# -- the next morning -------------------------------------------------------


def test_a_day_goes_on_until_four_in_the_morning() -> None:
    night = day("past midnight")
    assert sight(night, now=at(3, 59)).title == night.title
    assert sight(night, now=at(4, 1)).title == "Nothing yet today."


@pytest.mark.parametrize("state", ["two Macs", "quiet", "day ended"])
def test_yesterday_is_not_passed_off_as_today(state: str) -> None:
    view = day(state)
    seen = sight(view, now=MORNING)
    assert (seen.title, seen.goal, seen.told, seen.begin) == ("Nothing yet today.", "", (), None)
    assert not seen.still and (seen.main, seen.last) == ("pause", "end")
    assert (seen.rows, seen.continue_from) == (view.pick_up, view.continue_from or ""), "there one can go on"


@pytest.mark.parametrize(("state", "date", "detail"), [
    ("two Macs", 23, "You stopped yesterday at 15:27."), ("day ended", 23, "You stopped yesterday at 18:40."),
    ("past midnight", 22, "You stopped at 1:40."), ("two Macs", 25, "You stopped on Tuesday at 15:27."),
    ("nothing yet", 23, "Your day will draw itself here."),
])
def test_the_new_day_is_what_cortex_itself_would_tell_of_it(state: str, date: int, detail: str) -> None:
    """The hours are those of a day that begins, whatever yesterday needed, and the marker is at now."""

    now = at(9, 12, day=date)
    seen = sight(day(state), now=now)
    assert (seen.title, seen.detail, seen.day) == ("Nothing yet today.", detail, f"2026-12-{date}")
    table = seen.table
    assert table is not None and table.now == now
    assert [tick.label for tick in table.ticks] == ["8", "10", "12", "14", "16", "18"]
    assert not (table.strokes or table.marks or table.underlined) and table.spoken == "No work recorded."
    assert [(lane.label, lane.note, lane.here) for lane in table.lanes] == [
        (lane.label, None, lane.here) for lane in day(state).table.lanes
    ], "that a Mac was away was said yesterday"


def test_before_the_first_hour_there_is_no_marker_yet() -> None:
    seen = sight(day(), now=at(6, 30, day=23))
    assert seen.table is not None and seen.table.now is None and seen.title == "Nothing yet today."


def quiet_until(until: int | None, kind: str = "quiet") -> Quieted:
    """As Cortex told it yesterday, at the time of the document."""

    return tell_quiet(Pause(kind, NOW, until), NOW, CALENDAR)


def test_quiet_that_lasts_over_the_night_does_not_keep_yesterdays_words() -> None:
    """Quiet hours do that every night."""

    until = at(9, 30, day=23)
    view = day("quiet", quieted=quiet_until(until))
    assert view.quieted is not None and view.quieted.title == "No suggestions until tomorrow at 9:30"
    seen = sight(view, now=MORNING)
    assert (seen.title, seen.goal) == ("Nothing yet today.", "")
    assert seen.detail == "You stopped yesterday at 15:27. No suggestions until 9:30."
    assert sight(view, now=until).detail == "You stopped yesterday at 15:27."


@pytest.mark.parametrize(("until", "title"), [
    (None, "Paused."), (at(9, 30, day=23), "Paused until 9:30."),
    (at(9, 30, day=24), "Paused until tomorrow at 9:30."),
])
def test_a_pause_until_told_otherwise_is_still_one_the_next_morning(until: int | None, title: str) -> None:
    """While Cortex is paused it measures nothing, so nobody tells it that somebody is back.
    "Until tomorrow" was said yesterday."""

    quieted = quiet_until(until, "pause")
    seen = sight(day("paused", title=f"{quieted.title}.", quieted=quieted), now=MORNING)
    assert seen.still and seen.title == title and (seen.main, seen.last) == ("resume", "end")
    assert seen.detail == "Nothing is measured or suggested."
    assert seen.table is not None and not seen.table.strokes, "but the line of yesterday is not today's"


@pytest.mark.parametrize("until", [at(16, 32), MORNING])
def test_a_pause_that_has_ended_over_night_is_none_any_more(until: int) -> None:
    seen = sight(day("paused", quieted=quiet_until(until, "pause")), now=MORNING)
    assert not seen.still and seen.title == "Nothing yet today."


def test_whoever_is_still_looked_on_in_the_morning_sees_nothing_private_either() -> None:
    seen = sight(day("screen shared"), now=MORNING)
    assert (seen.title, seen.detail) == LOOKED_ON and not seen.hears_goals


def test_the_question_is_no_goal() -> None:
    assert QUESTION not in repr(sight(day("no goal"))), "whoever draws it asks it"
