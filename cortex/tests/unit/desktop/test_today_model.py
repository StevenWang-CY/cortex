"""What there is to say about today, whatever was told and however late. No Qt in here."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from cortex.apps.desktop_shell.views.now import STARTING, STOPPING, Away
from cortex.apps.desktop_shell.views.today.model import QUESTION, Heard, Sight
from cortex.libs.schemas.views import DayView, Quieted
from cortex.link.shared import Pause
from cortex.scripts.desktop_scenes import STOPPED, after, documents
from cortex.services.presentation.quieted import tell_quiet
from cortex.services.presentation.words import LOOKED_ON, Calendar

ZONE = ZoneInfo("Europe/Berlin")
CALENDAR = Calendar(ZONE)


def at(hour: int, minute: int = 0, day: int = 22) -> int:
    return int(datetime(2026, 12, day, hour, minute, tzinfo=ZONE).timestamp() * 1000)


NOW, MORNING = at(15, 28), at(9, 12, day=23)


def day(state: str = "two Macs", **other: Any) -> DayView:
    return DayView.model_validate(documents("day")[state]).model_copy(update=other)


def sight(view: DayView | None = None, away: Away | None = None, now: int = NOW) -> Sight:
    latest = Heard()
    latest.hear_away(away)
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
    assert not seen.asks and sight(day("the first minutes")).asks, "until there is something to say"
    assert "finish the failing parser test" in seen.recent_goals


@pytest.mark.parametrize(("state", "last"), [("paused", "end"), ("day ended", "quit")])
def test_while_cortex_is_held_nobody_sets_a_goal_and_the_way_back_is_offered(state: str, last: str) -> None:
    """A pause keeps nobody from going home. Only when the day is over there is nothing to end."""

    view = day(state)
    seen = sight(view, now=view.table.now or 0)
    assert seen.still and seen.goal is None and (seen.main, seen.last) == ("resume", last)
    assert (seen.title, seen.detail) == (view.title, view.detail)
    assert seen.hears_goals, "whoever has begun before the pause may finish"


@pytest.mark.parametrize(("state", "words", "can_speak"), [
    ("quiet", "No suggestions until 15:45.", True), ("a quiet hour", "No suggestions until 16:00.", False),
    ("two Macs", "", False), ("paused", "", False),
])
def test_quiet_is_said_by_itself_and_ended_by_whoever_has_asked_for_it(
    state: str, words: str, can_speak: bool
) -> None:
    seen = sight(day(state))
    assert (seen.quiet, seen.can_speak) == (words, can_speak)


def test_quiet_is_no_pause() -> None:
    view = day("quiet")
    seen = sight(view)
    assert not seen.still and (seen.main, seen.last) == ("pause", "end") and seen.goal == view.title
    assert seen.detail == view.detail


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
    assert (seen.title, seen.detail) == ("Paused until 16:32.", LOOKED_ON[0])
    assert seen.still and not seen.hears_goals


def test_quiet_goes_on_while_others_look_on() -> None:
    quiet = Quieted(kind="quiet", until=at(15, 45), title="No suggestions until 15:45")
    seen = sight(day("screen shared", quieted=quiet))
    assert (seen.detail, seen.quiet) == (LOOKED_ON[1], "No suggestions until 15:45.")


# -- without Cortex ---------------------------------------------------------


@pytest.mark.parametrize("away", [STARTING, STOPPING, STOPPED, after("no window")])
def test_what_cortex_cannot_say_itself_is_said_for_it(away: Away) -> None:
    for view in (None, day(), day("paused")):
        seen = sight(view, away)
        assert (seen.title, seen.detail, seen.remedies) == (away.title, away.text, away.remedies)
        assert seen.main is None and seen.goal is None and not seen.rows and not seen.told
        assert not seen.hears_goals, "nobody would"
        assert seen.still, "nothing is measured"


def test_whoever_cannot_have_cortex_can_leave_it_and_is_offered_that_once() -> None:
    assert [sight(None, away).last for away in (STARTING, STOPPING)] == [None, None], "in a moment"
    assert sight(None, STOPPED).last == "quit"
    slow = after("slow")
    assert "quit" in slow.remedies, "in the menu it stands with the others"
    assert sight(None, slow).remedies == ("log",) and sight(None, slow).last == "quit"


def test_somebody_who_has_quit_is_leaving() -> None:
    latest = Heard()
    for away, leaving in ((None, False), (STOPPING, True), (STOPPED, False)):
        latest.hear_away(away)
        assert latest.is_leaving is leaving


def test_the_day_so_far_stays_to_be_seen_without_claiming_to_know_where_it_stands() -> None:
    seen = sight(day(), STOPPED)
    assert seen.table is not None and seen.table.now is None
    assert seen.table.strokes == day().table.strokes and seen.day == day().day
    assert sight(day(), STOPPED, now=at(9, day=23)).table is None, "that was yesterday"


def test_until_the_first_document_it_is_starting() -> None:
    """The line is open, and nothing has been said yet."""

    assert sight(None).title == "Starting Cortex."


# -- late, twice, and from before -------------------------------------------


def test_an_older_document_changes_nothing() -> None:
    latest = Heard()
    latest.hear_away(None)
    latest.hear_day(day(rev=7, title="the newer one"))
    latest.hear_day(day(rev=6, title="the older one"))
    assert latest.sight(NOW, CALENDAR).title == "the newer one"
    latest.hear_day(day(rev=8, title="the newest one"))
    assert latest.sight(NOW, CALENDAR).title == "the newest one"


def test_a_cortex_that_was_never_away_goes_on_counting() -> None:
    latest = Heard()
    latest.hear_away(None)
    latest.hear_day(day(rev=7, title="the newer one"))
    latest.hear_away(None)
    latest.hear_day(day(rev=6, title="the older one"))
    assert latest.sight(NOW, CALENDAR).title == "the newer one"


@pytest.mark.parametrize("away", [STARTING, STOPPED])
def test_a_cortex_that_was_away_counts_from_the_beginning(away: Away) -> None:
    latest = Heard()
    latest.hear_away(None)
    latest.hear_day(day(rev=700))
    latest.hear_away(away)
    latest.hear_away(None)
    latest.hear_day(day(rev=1, title="after the restart"))
    assert latest.sight(NOW, CALENDAR).title == "after the restart"


def test_the_marker_goes_on_while_nobody_says_anything() -> None:
    """Nothing is told during a break. Whoever is back from lunch is not still at twelve."""

    assert (table := sight(day(), now=at(16, 40)).table) is not None and table.now == at(16, 40)
    assert (table := sight(day(), now=at(18, 30)).table) is not None and table.now is None, "beyond the last hour"


# -- the next morning -------------------------------------------------------


def test_in_a_pause_the_marker_stays_where_the_day_was_stopped() -> None:
    view = day("paused")
    assert [sight(view, now=now).table for now in (NOW, NOW + 40 * 60_000)] == [view.table] * 2
    assert view.table.agreed is not None and sight(view, STOPPED).table == view.table.model_copy(
        update={"now": None, "parts": ()}
    ), "unless nobody is there to say so"


def test_a_day_goes_on_until_four_in_the_morning() -> None:
    night = day("past midnight")
    assert sight(night, now=at(3, 59)).title == night.title
    assert sight(night, now=at(4, 1)).title == QUESTION


@pytest.mark.parametrize("state", ["two Macs", "quiet", "day ended"])
def test_yesterday_is_not_passed_off_as_today(state: str) -> None:
    view = day(state)
    seen = sight(view, now=MORNING)
    assert (seen.title, seen.goal, seen.told, seen.begin) == (QUESTION, "", (), None)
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
    assert (seen.title, seen.detail, seen.day) == (QUESTION, detail, f"2026-12-{date}")
    table = seen.table
    assert table is not None and table.now == now
    assert [tick.label for tick in table.ticks] == ["8", "10", "12", "14", "16", "18"]
    assert not (table.strokes or table.marks or table.underlined) and table.spoken == "No work recorded."
    assert table.lanes == day(state).table.lanes


def test_for_whoever_is_up_before_the_first_hour_the_hours_begin_earlier() -> None:
    seen = sight(day(), now=at(6, 30, day=23))
    assert seen.table is not None and seen.table.now == at(6, 30, day=23) and seen.title == QUESTION
    assert seen.table.ticks[0].label == "6"


def quiet_until(until: int | None, kind: str = "quiet") -> Quieted:
    """As Cortex told it yesterday, at the time of the document."""

    return tell_quiet(Pause(kind, NOW, until), NOW, CALENDAR)


def test_quiet_that_lasts_over_the_night_does_not_keep_yesterdays_words() -> None:
    """Quiet hours do that every night."""

    until = at(9, 30, day=23)
    view = day("quiet", quieted=quiet_until(until))
    assert view.quieted is not None and view.quieted.title == "No suggestions until tomorrow at 9:30"
    seen = sight(view, now=MORNING)
    assert (seen.title, seen.goal) == (QUESTION, "")
    assert (seen.detail, seen.quiet, seen.can_speak) == (
        "You stopped yesterday at 15:27.", "No suggestions until 9:30.", True,
    )
    assert sight(view, now=until).quiet == ""


@pytest.mark.parametrize(("until", "title", "agreed"), [
    (None, "Paused.", None), (at(9, 30, day=23), "Paused until 9:30.", "9:30"),
    (at(9, 30, day=24), "Paused until tomorrow at 9:30.", None),
])
def test_a_pause_until_told_otherwise_is_still_one_the_next_morning(
    until: int | None, title: str, agreed: str | None
) -> None:
    """While Cortex is paused it measures nothing, so nobody tells it that somebody is back.
    "Until tomorrow" was said yesterday."""

    quieted = quiet_until(until, "pause")
    seen = sight(day("paused", title=f"{quieted.title}.", quieted=quieted), now=MORNING)
    assert seen.still and seen.title == title and (seen.main, seen.last) == ("resume", "end")
    assert seen.detail == "Nothing is measured or suggested."
    assert seen.table is not None and not seen.table.strokes, "but the line of yesterday is not today's"
    assert seen.table.now == at(8, day=23), "it holds from the first hour on"
    assert (seen.table.agreed and seen.table.agreed.label) == agreed


@pytest.mark.parametrize("until", [at(16, 32), MORNING])
def test_a_pause_that_has_ended_over_night_is_none_any_more(until: int) -> None:
    seen = sight(day("paused", quieted=quiet_until(until, "pause")), now=MORNING)
    assert not seen.still and seen.title == QUESTION


def test_whoever_is_still_looked_on_in_the_morning_sees_nothing_private_either() -> None:
    seen = sight(day("screen shared"), now=MORNING)
    assert (seen.title, seen.detail) == LOOKED_ON and not seen.hears_goals


def test_the_question_is_no_goal() -> None:
    seen = sight(day("nothing yet"))
    assert (seen.title, seen.goal, seen.asks) == (QUESTION, "", True)
