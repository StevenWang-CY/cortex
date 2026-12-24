"""What a view knows better than the latest document: that Cortex is away, and what time it is."""

from __future__ import annotations

import time
from typing import get_args

import pytest

from cortex.apps.desktop_shell.views.now import (
    STARTING,
    STOPPING,
    Kind,
    Running,
    Trouble,
    away,
    marked,
    this_moment,
    while_away,
)
from cortex.libs.schemas.views import Timetable
from cortex.services.presentation.words import HOUR_MS, MINUTE_MS

NINE = 1_797_242_400_000


def table(now: int | None) -> Timetable:
    """A day from nine to five, as the document had it."""

    return Timetable(start=NINE, end=NINE + 8 * HOUR_MS, now=now, spoken="From nine to five.")


def test_the_time_is_that_of_the_documents() -> None:
    assert abs(this_moment() - time.time() * 1000) < 1_000 and isinstance(this_moment(), int)


@pytest.mark.parametrize(
    ("running", "title"),
    [
        ("starting", "Starting Cortex."),
        ("stopping", "Stopping Cortex."),
        ("stopped", "Cortex isn’t running on this Mac."),
    ],
)
def test_while_cortex_is_away_that_is_what_is_said(running: Running, title: str) -> None:
    said = while_away(running)
    assert said is not None and said[0] == title and said[1]


def test_while_it_is_there_it_speaks_for_itself() -> None:
    assert while_away("running") is None
    assert while_away("running", "Cortex didn’t start.", "It was there after all.") is None


def test_why_a_start_or_a_stop_failed_is_known_to_whoever_tried_it() -> None:
    said = while_away("stopped", "Cortex didn’t start.", "Something else uses its port.")
    assert said == ("Cortex didn’t start.", "Something else uses its port.")
    assert while_away("stopping", "Cortex may still be running.") == ("Cortex may still be running.", "")


def test_there_is_nothing_to_say_while_it_is_there() -> None:
    assert away("running") is None and away("running", Trouble("slow")) is None
    assert (away("starting"), away("stopping"), away("stopped")) == (STARTING, STOPPING, STOPPING)


@pytest.mark.parametrize("kind", get_args(Kind))
def test_each_trouble_says_what_happened_and_what_helps(kind: Kind) -> None:
    said = away("starting" if kind == "slow" else "stopped", Trouble(kind, "11:31"))
    assert said is not None and said.title.startswith(("Cortex", "Your days", "The disk")), said
    assert "{" not in said.text and said.title.endswith(".")
    # Whether another Cortex answers is known in a moment. Until then there is nothing to press.
    assert bool(said.remedies) is bool(said.text) is (kind != "already")
    assert ("log" in said.text) <= ("log" in said.remedies)


def test_a_day_that_somebody_was_in_is_kept_up_to_the_end() -> None:
    said = away("stopped", Trouble("stopped", "11:31"))
    assert said is not None
    assert (said.title, said.text) == ("Cortex has stopped.", "Your day is kept up to 11:31. Start it to go on.")
    assert said.remedies == ("start", "log")


def test_what_another_program_has_taken_is_named() -> None:
    port, database = away("stopped", Trouble("taken", "port 9472")), away("stopped", Trouble("taken"))
    assert port is not None and database is not None
    assert port.text == "Another program uses port 9472, which it needs."
    assert database.text == "Another program uses its database, which it needs."


@pytest.mark.parametrize("kind", ["newer", "unreadable"])
def test_what_cannot_help_is_not_offered(kind: Kind) -> None:
    said = away("stopped", Trouble(kind))
    assert said is not None and not {"start", "again"} & {*said.remedies}


@pytest.mark.parametrize("kind", get_args(Kind))
def test_nobody_is_sent_to_a_log_that_is_not_there(kind: Kind) -> None:
    said = away("starting" if kind == "slow" else "stopped", Trouble(kind, log=False))
    assert said is not None and "log" not in said.remedies and "log" not in said.text


def test_the_marker_stands_at_the_present_minute_however_old_the_document_is() -> None:
    told, later = table(NINE + HOUR_MS), NINE + 3 * HOUR_MS + 17 * MINUTE_MS
    assert marked(told, later).now == later
    assert marked(told, later + 59_999) == marked(told, later), "nothing is drawn anew within a minute"
    assert marked(told, later + MINUTE_MS).now == later + MINUTE_MS
    rest = marked(told, later).model_copy(update={"now": told.now})
    assert rest == told, "nothing else is touched"


def test_there_is_none_while_nobody_can_say_how_the_day_stands() -> None:
    assert marked(table(NINE + HOUR_MS), None).now is None


@pytest.mark.parametrize("minutes", [-1, 8 * 60 + 1])
def test_there_is_none_beside_the_line(minutes: int) -> None:
    assert marked(table(NINE + HOUR_MS), NINE + minutes * MINUTE_MS).now is None


def test_a_day_that_is_over_gets_none() -> None:
    over = table(None)
    assert marked(over, NINE + HOUR_MS) is over
