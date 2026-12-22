"""What the surfaces draw.

The desktop app, the browser and the editor show the same day, the same
suggestion and the same Macs. The daemon composes each of these once, words
included, and sends the result. A surface draws it and reports what a person
pressed. No surface works out a state, a sentence or a deadline on its own, so
no two of them can disagree, and none can claim more than the daemon can prove.

``cortex.services.presentation`` builds these documents.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class View(BaseModel):
    """Common to all documents."""

    model_config = ConfigDict(extra="forbid", frozen=True)


# -- the day ----------------------------------------------------------------


class Lane(View):
    """One Mac: one ruled line."""

    label: str = Field(description="What the person calls this Mac. Never the computer's name.")
    note: str | None = Field(default=None, description="For example 'away since 14:02'.")
    here: bool = Field(default=False, description="This very Mac.")


class Stroke(View):
    """The person was at this Mac, from here to there."""

    lane: int = Field(ge=0)
    start: int = Field(ge=0, description="Unix milliseconds.")
    end: int = Field(ge=0, description="Unix milliseconds.")


class Mark(View):
    """Cortex spoke at this moment."""

    lane: int = Field(ge=0)
    at: int = Field(ge=0)


class Tick(View):
    """A labelled hour."""

    at: int = Field(ge=0)
    label: str


class Timetable(View):
    """A day as lines: hours run across, Macs lie below one another."""

    start: int = Field(ge=0)
    end: int = Field(ge=0)
    now: int | None = Field(default=None, description="Where the marker stands. Past days have none.")
    ticks: tuple[Tick, ...] = ()
    lanes: tuple[Lane, ...] = ()
    strokes: tuple[Stroke, ...] = Field(default=(), description="In order of time.")
    marks: tuple[Mark, ...] = ()
    spoken: str = Field(description="The same in one sentence, for those who listen.")


class PastDay(View):
    """One line of the week, or of the list of days."""

    date: str = Field(description="ISO date, local to this Mac.")
    label: str = Field(description="'Wednesday', or 'Today'.")
    detail: str = Field(default="", description="'16 Dec'.")
    total: str = Field(description="'5 h 10'.")
    table: Timetable


class PickUp(View):
    """Something to carry on with."""

    id: str = Field(description="Names exactly what is shown; a changed row has a new id.")
    title: str
    detail: str = ""
    href: str | None = Field(default=None, description="Set if this browser can simply open it.")
    note: str | None = Field(default=None, description="Why it cannot be opened here, if so.")


class Quieted(View):
    """Cortex is paused, or keeps its suggestions to itself."""

    kind: Literal["quiet", "pause", "day"]
    until: int | None = None
    title: str = Field(description="'Paused until 16:32'.")
    detail: str = Field(default="", description="'From Mac Studio, at 15:40.'")


class DayView(View):
    """Today: the first thing on every surface."""

    rev: int = Field(ge=0, description="A surface ignores an older document.")
    title: str = Field(description="The goal in the person's own words, or a short sentence.")
    title_is_goal: bool = False
    detail: str = ""
    day: str = Field(description="ISO date. A document from yesterday is not today's.")
    date: str = Field(description="'Tuesday 22 December'.")
    table: Timetable
    pick_up: tuple[PickUp, ...] = Field(default=(), max_length=6)
    continue_from: str | None = Field(
        default=None, description="Set to a Mac's label if all rows can be opened here at once."
    )
    week: tuple[PastDay, ...] = Field(default=(), max_length=7)
    quieted: Quieted | None = None
    hide_words: bool = Field(
        default=False, description="The screen is being shared: draw the line, keep the words."
    )
    recent_goals: tuple[str, ...] = Field(default=(), max_length=12)


class DaysView(View):
    """Reply to a request for past days, the latest first."""

    days: tuple[PastDay, ...] = ()
    before: str | None = Field(default=None, description="Ask again with this date for more.")


# -- a suggestion -----------------------------------------------------------


class StepView(View):
    """One change: a stop on the line."""

    id: str
    text: str = Field(description="'Open str.split in the Python docs', later 'str.split is open'.")
    where: str = Field(description="'Chrome', 'VS Code'.")
    state: Literal["proposed", "working", "done", "undone", "yours", "failed", "unsure"]


class Choice(View):
    """Something the person can press, and what it asks for."""

    act: Literal["do", "undo", "not_now", "why", "close"]
    label: str
    marked: bool = Field(default=False, description="Drawn with the highlighter: it can still be undone.")


class SuggestionView(View):
    """The one suggestion there is, in every phase of its life."""

    rev: int = Field(ge=0)
    id: str
    manifest_sha256: str | None = Field(
        default=None, description="What 'do' agrees to, exactly. Sent back with the click."
    )
    step_ids: tuple[str, ...] = Field(default=(), description="The steps 'do' covers.")
    phase: Literal[
        "proposed", "working", "done", "undoing", "undone", "nothing", "unsure", "gone"
    ]
    title: str
    text: str = ""
    steps: tuple[StepView, ...] = ()
    main: Choice | None = None
    note: str = Field(default="", description="Beside the button: 'for 4 more minutes'.")
    asides: tuple[Choice, ...] = Field(default=(), max_length=3)
    why: tuple[str, ...] = Field(default=(), description="Shown on request, one fact per line.")
    ends: int | None = Field(default=None, description="The surface puts it away at this time.")


# -- the Macs ---------------------------------------------------------------


class MacView(View):
    id: str
    label: str
    line: str = Field(description="'Speaks for Cortex until you move'.")
    here: bool = False
    speaks: bool = False
    connected: bool = False


class InvitationView(View):
    """The code to type in on the other Mac."""

    code: str
    until: int


class ArrivalView(View):
    """A Mac that knows the code and waits for a yes."""

    label: str
    model: str


class TroubleView(View):
    title: str
    text: str
    act: Literal["link_again", "leave", "check_clock", "update", "retry"] | None = None
    label: str | None = None


class MacsView(View):
    """The page 'Your Macs'. Goes to the desktop app alone."""

    rev: int = Field(ge=0)
    state: Literal["alone", "inviting", "joining", "connecting", "connected", "apart"]
    line: str = Field(description="'Connected through relay.example.com'.")
    macs: tuple[MacView, ...] = ()
    invitation: InvitationView | None = None
    arrival: ArrivalView | None = None
    trouble: TroubleView | None = None
    shares_day: bool = True
    shares_goals: bool = True
    shares_workspace: bool = False
    speaks_apart: bool = Field(
        default=False, description="May still speak when the others cannot be reached."
    )
    relay: str = ""
    unsent: int = Field(default=0, ge=0)


# -- what comes back --------------------------------------------------------


class SuggestionAct(View):
    """A person pressed something on a suggestion."""

    id: str
    act: Literal["do", "undo", "not_now", "why", "close"]
    manifest_sha256: str | None = None
    step_ids: tuple[str, ...] = ()
    request_id: str = Field(description="The same press twice has the same id.")


class PickUpAct(View):
    """A person chose rows to carry on with here."""

    ids: tuple[str, ...] = Field(min_length=1, max_length=6)
    request_id: str


class PauseAct(View):
    """A person asked for quiet, or for its end."""

    kind: Literal["quiet", "pause", "day", "resume"]
    minutes: int | None = Field(default=None, ge=1, le=24 * 60)


class OpenPage(View):
    """A page the person had open and was not done with."""

    url: str = Field(max_length=2_048)
    title: str = Field(max_length=160)
    detail: str = Field(default="", max_length=40, description="'page 8 of 24'.")
    seen: int = Field(ge=0)


class OpenFile(View):
    """Where the cursor stood."""

    repository: str = Field(max_length=200, description="'github.com/owner/name', never a path.")
    path: str = Field(max_length=1_024, description="Relative to the repository.")
    line: int = Field(ge=1)
    branch: str = Field(default="", max_length=200)


class WorkspaceReport(View):
    """What a browser or an editor has open that could be carried on elsewhere."""

    pages: tuple[OpenPage, ...] = Field(default=(), max_length=5)
    file: OpenFile | None = None


__all__ = [
    "ArrivalView", "Choice", "DayView", "DaysView", "InvitationView", "Lane", "MacView",
    "MacsView", "Mark", "OpenFile", "OpenPage", "PastDay", "PauseAct", "PickUp", "PickUpAct",
    "Quieted", "StepView", "Stroke", "SuggestionAct", "SuggestionView", "Tick", "Timetable",
    "TroubleView", "View", "WorkspaceReport",
]
