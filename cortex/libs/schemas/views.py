"""What the surfaces draw.

The desktop app, the browser and the editor show the same day, the same
suggestion and the same Macs. The daemon composes each of these once, words
included, and sends the result. A surface draws it and reports what a person
pressed. No surface works out a state, a sentence or a deadline on its own, so
no two of them can disagree, and none can claim more than the daemon can prove.

``cortex.services.presentation`` builds these documents.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class View(BaseModel):
    """Common to all documents."""

    model_config = ConfigDict(extra="forbid", frozen=True)


# -- the day ----------------------------------------------------------------


class Lane(View):
    """One Mac: one ruled line."""

    label: str = Field(description="What the person calls this Mac. Never the computer's name.")
    here: bool = Field(default=False, description="This very Mac.")


class Stroke(View):
    """The person was at this Mac, from here to there."""

    lane: int = Field(ge=0)
    start: int = Field(ge=0, description="Unix milliseconds.")
    end: int = Field(ge=0, description="Unix milliseconds.")
    weight: tuple[Annotated[int, Field(ge=0, le=100)], ...] = Field(
        default=(),
        description="How much heavier than usual the line is, from 0 to 100, at even distances"
        " from its beginning to its end: there somebody was with one thing. 0 is usual, less than"
        " usual, and whatever nobody can tell. Nothing at all if it is 0 everywhere.",
    )


class Underline(View):
    """A stretch that was hard going, marked below the line as with a pencil."""

    lane: int = Field(ge=0)
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    text: str = Field(description="A fact: 'the same error for twenty-nine minutes'.")


class Word(View):
    """What the person can say about a stretch of their day. It has the last word."""

    word: Literal["hard", "usual", "easy", "not one thing"]
    label: str = Field(description="'It wasn’t'.")


class Part(View):
    """A stretch of the day at this Mac, for a press on the line."""

    start: int = Field(ge=0)
    end: int = Field(ge=0)
    said: str = Field(description="'9:14 to 10:08, with one thing.'")
    told: bool = Field(
        default=False, description="There is something to say but the hours: the arrows stop here."
    )
    words: tuple[Word, ...] = Field(default=(), max_length=2)


class Mark(View):
    """Cortex spoke at this moment."""

    lane: int = Field(ge=0)
    at: int = Field(ge=0)
    said: str = Field(default="", description="'Cortex spoke at 11:58.'")


class Tick(View):
    """A labelled hour."""

    at: int = Field(ge=0)
    label: str


class Timetable(View):
    """A day as lines: hours run across, Macs lie below one another."""

    start: int = Field(ge=0)
    end: int = Field(ge=0)
    now: int | None = Field(
        default=None, description="Where the marker stands. Past days have none, and a day that was"
        " paused or ended stands still where that was.",
    )
    agreed: Tick | None = Field(
        default=None, description="When the pause is over, if that is on this day: '16:32'."
    )
    ticks: tuple[Tick, ...] = ()
    lanes: tuple[Lane, ...] = ()
    strokes: tuple[Stroke, ...] = Field(default=(), description="In order of time.")
    underlined: tuple[Underline, ...] = Field(default=(), max_length=2)
    marks: tuple[Mark, ...] = ()
    parts: tuple[Part, ...] = Field(
        default=(), description="The first that covers a moment is the one that is meant there."
    )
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
    by_hand: bool = Field(
        default=False,
        description="Somebody has asked for this quiet, so they can end it: a PauseAct of the kind"
        " 'resume'. The quiet hours of their week, and a Mac that is out of touch, end by themselves.",
    )


class DayView(View):
    """Today: the first thing on every surface."""

    rev: int = Field(ge=0, description="A surface ignores an older document.")
    title: str = Field(description="The goal in the person's own words, or a short sentence.")
    title_is_goal: bool = False
    asks: bool = Field(
        default=False, description="The title is a question, and a press on it writes the goal."
    )
    detail: str = ""
    told: tuple[str, ...] = Field(
        default=(), max_length=2,
        description="What the day was like, in facts. A sentence each, shown under the line.",
    )
    begin: PickUp | None = Field(
        default=None,
        description="Offered when the day has ended: a row like those to pick up, with a place such"
        " as 'parser.py, line 88'. Once it was pressed, its note says that tomorrow begins there.",
    )
    day: str = Field(
        description="ISO date of the day that somebody is at. Whoever works past four in the morning"
        " is still at the one before."
    )
    until: int | None = Field(
        default=None,
        description="Unix ms. From then on this day is over, unless Cortex has told another"
        " document. It always says so. Without it, the date tells.",
    )
    date: str = Field(description="'Tuesday 22 December'.")
    hours24: bool = Field(
        default=True, description="How this Mac writes the hours: '14:20', or else '2:20 pm'."
    )
    table: Timetable
    pick_up: tuple[PickUp, ...] = Field(default=(), max_length=6)
    continue_from: str | None = Field(
        default=None, description="Set to a Mac's label if all rows can be opened here at once."
    )
    week: tuple[PastDay, ...] = Field(default=(), max_length=7)
    quieted: Quieted | None = None
    hide_words: bool = Field(
        default=False,
        description="Others may see the screen. Nothing private is in here then; do not go on "
        "showing what was known before, nor the suggestion.",
    )
    recent_goals: tuple[str, ...] = Field(default=(), max_length=12)


class DaysView(View):
    """Reply to a request for past days, the latest first."""

    days: tuple[PastDay, ...] = ()
    before: str | None = Field(default=None, description="Ask again with this date for more.")


# -- focus and strain -------------------------------------------------------


class HowRow(View):
    """The row in which somebody can say how the last half hour was."""

    text: str = Field(description="What it does, or 'Hard going, you said at 14:32. Holds until about 16:30.'")
    answers: tuple[Word, ...] = Field(default=(), max_length=3, description="What they can say.")
    said: Word | None = Field(
        default=None, description="What they have said, instead of the answers. Its label takes it back."
    )


class LearnedView(View):
    """What can be told from their own answers, and how often that would have been right."""

    title: str = Field(description="'It can’t tell yet.'")
    text: str


class FocusView(View):
    """The page 'Focus and strain'. Goes to the desktop app alone, while it is seen."""

    rev: int = Field(ge=0)
    on: bool = Field(default=True, description="Without it, there is nothing here but the first line.")
    title: str = Field(description="'With one thing since 14:20.'")
    text: str
    usual: Timetable | None = Field(default=None, description="A day like most of theirs, as one line.")
    usual_note: str = ""
    silent: str = Field(
        default="",
        description="Which browser or editor does not say what is in it. Empty if the title says it.",
    )
    connect: str = Field(
        default="",
        description="The button for that: 'Connect Chrome'. Without `silent` it belongs to the title:"
        " nothing can be told without it.",
    )
    how: HowRow | None = None
    learned: LearnedView | None = None


class QuestionView(View):
    """'How was the last half hour?' A small window asks it a few times a day, if somebody has switched
    that on. Goes to the desktop app alone."""

    rev: int = Field(ge=0)
    id: str = Field(description="Empty: nobody is asked any more, and the window goes.")
    title: str = ""
    text: str = Field(default="", description="What it is for. Only the first time.")
    answers: tuple[Word, ...] = Field(default=(), max_length=3)
    start: int = Field(default=0, ge=0, description="It is about this time, and so is the answer.")
    end: int = Field(default=0, ge=0)
    ends: int | None = Field(default=None, description="The window goes by itself then.")


# -- the camera --------------------------------------------------------------


class CameraChoice(View):
    id: str
    name: str
    chosen: bool = False


class LookRow(View):
    """What there is to say beside the switches of the camera."""

    there: bool = Field(
        default=True, description="There is a camera. Without one there is nothing to switch on."
    )
    note: str = Field(default="", description="'macOS will ask you first.', or when it last looked.")
    allow: str = Field(
        default="", description="Set if macOS forbids it: the button that opens its settings."
    )
    cameras: tuple[CameraChoice, ...] = Field(
        default=(),
        description="Only if there is a choice. The one of this Mac comes first. While none is"
        " chosen, none is used."
    )


class SeenRow(View):
    """One thing that the camera tells of somebody at this moment."""

    name: str = Field(description="'Pulse'.")
    said: str = Field(description="'72 a minute'.")


class Curve(View):
    """What the camera has read of one thing, all through today."""

    name: str = Field(description="'Pulse'.")
    said: str = Field(description="'64 to 81 a minute, usually 70'.")
    usual: int = Field(
        ge=0, le=100, description="How high the thin line lies, in hundredths of the room. It is what is"
        " usual for this person, or the middle of today as long as nobody knows that.",
    )
    heights: tuple[Annotated[int, Field(ge=0, le=100)] | None, ...] = Field(
        description="The line, every five minutes. Nothing where nobody could tell."
    )


class SeenDay(View):
    """Today, as the camera has seen it: a few lines over the same hours."""

    start: int = Field(ge=0, description="Unix milliseconds, as is the end.")
    end: int = Field(ge=0)
    ticks: tuple[Tick, ...] = ()
    first: int = Field(ge=0, description="The moment of the first height of each line.")
    curves: tuple[Curve, ...] = Field(max_length=3)
    note: str = Field(description="What the thin line is.")


class CameraView(View):
    """The page 'Camera'. Goes to the desktop app alone, while it is seen."""

    rev: int = Field(ge=0)
    title: str = Field(description="'The camera is open.'")
    text: str = ""
    open: bool = Field(default=False, description="Then the points of the face are drawn, see Face.")
    seen: tuple[SeenRow, ...] = Field(default=(), max_length=6, description="Beside them.")
    look: LookRow = LookRow()
    minute: bool = Field(default=True, description="Somebody can ask for a look of a minute.")
    today: SeenDay | None = Field(default=None, description="Nothing before there is enough to draw.")


# -- what became of what was said -------------------------------------------


class Silence(View):
    """Cortex has stopped speaking about something, because nobody took it up."""

    reason: str = Field(description="The rule's name, or 'break'.")
    line: str = Field(description="'Silent until Monday.'")
    label: str = Field(description="'Speak again'.")


class SpokenView(View):
    """For the page 'Interruptions'. Goes to the desktop app alone, while it is seen."""

    rev: int = Field(ge=0)
    text: str = Field(default="", description="What came of the last four weeks. Empty until there is something.")
    silent: tuple[Silence, ...] = Field(default=(), max_length=8)


# -- a suggestion -----------------------------------------------------------


class StepView(View):
    """One change: a stop on the line."""

    id: str
    text: str = Field(description="'Open re.match in the Python docs', later 're.match in the Python docs'.")
    where: str = Field(description="'docs.python.org', 'VS Code'. Once it is over, what became of it: 'closed again'.")
    state: Literal["proposed", "working", "done", "undone", "yours", "failed", "unsure"]


class Choice(View):
    """Something the person can press, and what it asks for."""

    act: Literal["do", "undo", "ask", "not_now", "why", "close", "breathe"]
    label: str
    marked: bool = Field(default=False, description="Drawn with the highlighter: it can still be undone.")


class SuggestionView(View):
    """The one suggestion there is, in every phase of its life."""

    rev: int = Field(
        ge=0, description="Puts all these documents in one order, whatever they are about."
    )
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
    note: str = Field(default="", description="Beside the button: 'until 15:32'.")
    asides: tuple[Choice, ...] = Field(default=(), max_length=3)
    why: tuple[str, ...] = Field(default=(), description="Shown on request, one fact per line.")
    ends: int | None = Field(default=None, description="The surface puts it away at this time.")


# -- what goes to Claude ----------------------------------------------------


class RequestView(View):
    """One request to Claude, from before it goes until something has come of it. Goes to the
    desktop app alone: every word of it is somebody's own business."""

    rev: int = Field(ge=0)
    id: str = Field(
        default="", repr=False, description="Sends exactly these words, once. Empty until there are any."
    )
    about: str = Field(
        default="",
        description="The suggestion it is about. Empty: it is an example, and never goes. Somebody reads"
        " what would go from now on without being shown first, and says 'Go ahead' to that.",
    )
    phase: Literal["preparing", "shown", "over", "sending", "failed", "nothing", "gone"]
    title: str
    text: str = ""
    words: str = Field(
        default="", max_length=10_000, repr=False,
        description="All that is said about the person and their work, letter for letter.",
    )
    code: str | None = Field(
        default=None,
        description="Whether the switch for the code in sight stands above the words, and what it says if"
        " that is not the usual: 'There is none now.' None: no code belongs to it, or nothing can be"
        " changed any more.",
    )
    secret: str = Field(default="", description="'One secret was taken out.'")
    keeps: str = Field(
        default="",
        description="Under the words, in one line, as long as it may go: 'Anthropic deletes it within 30"
        " days. It can cost five cents at most.'",
    )
    rules: str = Field(default="", description="The address where they say how long they keep it.")
    holds: str = Field(
        default="", description="With an example: when such a one stays here although it might go."
    )
    send: str = Field(
        default="", description="The button that sends it, or says 'Go ahead'. None if empty."
    )
    again: str = Field(default="", description="The button that makes a new one: 'Show it anew'.")
    note: str = Field(default="", description="Beside the buttons: why it cannot be sent.")


class WentRow(View):
    """One request that has gone, or may have."""

    id: str = Field(repr=False)
    title: str = Field(repr=False, description="What had happened: 'The same error for eight minutes.'")
    line: str = Field(
        repr=False,
        description="Where that was, when it went, and what became of it: 'parser.py, line 88. Today at"
        " 14:02. You opened it.'",
    )
    words: str = Field(repr=False)
    came: str = Field(description="'This came back, for less than one cent:', or why nothing did.")
    reply: str = Field(default="", repr=False)


class WentView(View):
    """What went to Claude in the last seven days, the latest first. An answer to the desktop."""

    title: str = Field(description="'Three requests in the last seven days.'")
    text: str = Field(default="", description="Who got them, if it was the same for all.")
    rows: tuple[WentRow, ...] = Field(default=(), max_length=50)


class ClaudeView(View):
    """How it stands with Claude, for its page in Settings while it is switched on. Goes to the
    desktop app alone: when it asks, and by itself when something else is to be said."""

    through: str = Field(description="As in Chosen. The window may have chosen another way meanwhile.")
    state: str = Field(
        description="'ready', or why it cannot be asked now, as `llm_engine/client.py` explains it"
    )
    came: str = Field(
        default="",
        description="What came of the last request, or of the question about a new key: 'works', or a"
        " reason from there. Empty as long as nobody was asked",
    )
    title: str = Field(description="'Claude is asked when you want it.'")
    text: str
    limit: str = Field(description="'In any 24 hours. $0.42 was spent.'")


# -- the Macs ---------------------------------------------------------------


class MacView(View):
    id: str
    label: str
    line: str = Field(description="'Last here at 14:02'.")
    here: bool = False
    in_use: bool = Field(
        default=False, description="The person is at this one, as far as anybody knows. One is."
    )
    connected: bool = False
    unlinking: bool = Field(
        default=False, description="Was unlinked here, and the relay does not know yet."
    )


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
    act: Literal["link_again", "leave", "check_clock", "update", "retry", "door_key"] | None = Field(
        default=None, description="'door_key' asks for the relay's new key and tries again."
    )
    label: str | None = None


class MacsView(View):
    """The page 'Your Macs'. Goes to the desktop app alone."""

    rev: int = Field(ge=0)
    state: Literal["alone", "inviting", "joining", "connecting", "connected", "apart"]
    title: str = Field(description="What somebody comes to find out: how they are linked, or what is wrong.")
    detail: str = ""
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


# -- what comes back --------------------------------------------------------

Moment = Annotated[int, Field(ge=0, le=4_102_444_800_000)]
"""Unix milliseconds that somebody else has sent. After the year 2100 they are a mistake."""


class SuggestionAct(View):
    """A person pressed something on a suggestion."""

    id: str
    act: Literal["do", "undo", "ask", "not_now", "why", "close", "breathe"]
    manifest_sha256: str | None = None
    step_ids: tuple[str, ...] = ()
    request_id: str = Field(description="The same press twice has the same id.")


class RequestAct(View):
    """A person pressed something on a request to Claude, or wants to read an example."""

    act: Literal["show", "send", "go ahead", "close"] = Field(
        description="'show' makes a new one in the place of the one that stood there."
    )
    about: str = Field(default="", max_length=128, description="As in RequestView: its place.")
    id: str = Field(
        default="", max_length=160, repr=False,
        description="For 'send' and 'go ahead': the very one that they have read.",
    )


class PickUpAct(View):
    """A person chose rows to carry on with here."""

    ids: tuple[str, ...] = Field(min_length=1, max_length=6)
    tomorrow: bool = Field(
        default=False, description="Not now: it is to be the first thing tomorrow. For `begin`."
    )
    request_id: str


class SpeakAct(View):
    """Cortex may speak about something again, although it was silent about it."""

    reason: str = Field(max_length=40)


class SaidAct(View):
    """A person said how a stretch of their day was, or took that back."""

    word: Literal["hard", "usual", "easy", "not one thing"]
    start: Moment | None = Field(
        default=None, description="Together with `end`. Without both it is about the last half hour."
    )
    end: Moment | None = None
    take_back: bool = False


class PauseAct(View):
    """A person asked for quiet, or for its end."""

    kind: Literal["quiet", "pause", "day", "resume"]
    minutes: int | None = Field(default=None, ge=1, le=24 * 60)


class OpenPage(View):
    """A page the person had open and was not done with."""

    url: str = Field(max_length=2_048)
    title: str = Field(max_length=160)
    detail: str = Field(default="", max_length=40, description="'page 8 of 24'.")
    seen: Moment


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
    repositories: tuple[Annotated[str, Field(max_length=200)], ...] = Field(
        default=(), max_length=20,
        description="All that are open in this window, whatever file is in front. Named like"
        " that of the file.",
    )


__all__ = [
    "ArrivalView", "CameraChoice", "CameraView", "Choice", "ClaudeView", "DayView", "DaysView",
    "FocusView", "HowRow", "InvitationView", "Lane", "LearnedView", "LookRow", "MacView", "MacsView",
    "Mark", "OpenFile", "OpenPage", "Part", "PastDay", "PauseAct", "PickUp", "PickUpAct",
    "QuestionView", "Quieted",
    "RequestAct", "RequestView", "SaidAct", "SeenRow", "Silence", "SpeakAct", "SpokenView", "StepView", "Stroke",
    "SuggestionAct", "SuggestionView", "Tick", "Timetable",
    "TroubleView", "Underline", "View", "WentRow", "WentView", "Word", "WorkspaceReport",
]
