"""What only the desktop app hears and says."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from cortex.libs.schemas.session_report import SessionReport

_DATE = r"^\d{4}-\d{2}-\d{2}$"

# -- past days --------------------------------------------------------------


class DaysRequest(BaseModel):
    """``REQUEST_DAYS``: fourteen days, those before a date if one is given."""

    before: str | None = Field(None, pattern=_DATE)


class SessionsRequest(BaseModel):
    """``REQUEST_SESSIONS``: what one day was made of."""

    day: str = Field(..., pattern=_DATE)


class GoalElsewhere(BaseModel):
    """Some time at another linked Mac, and what it was for. That Mac has told no more of it."""

    mac: str = Field(description="What the person calls it, as beside its line of the day")
    start: int = Field(description="Unix milliseconds")
    end: int = Field(description="Unix milliseconds")
    goal: str


class SessionsReply(BaseModel):
    """``SESSIONS``: the stays of that day at this Mac, the first one first."""

    day: str
    sessions: list[SessionReport] = Field(default_factory=list)
    elsewhere: list[GoalElsewhere] = Field(default_factory=list)
    unreadable: int = Field(
        0, ge=0, description="So many more were kept of this day, and their files are damaged"
    )
    error: str | None = Field(None, description="Why none of them could be read")
    withheld: bool = Field(
        False, description="Others can see the screen, so nobody is told what somebody was on"
    )


class WentRequest(BaseModel):
    """``REQUEST_WENT``: what went to Claude."""

    forget: bool = Field(False, description="Erase all of it first")


class MacNews(BaseModel):
    """``MAC_NEWS``: something has happened to this Mac, or is about to."""

    what: Literal["falls asleep", "is awake", "clock was set"]


# -- the breathing screen ---------------------------------------------------


class BreathingScreen(BaseModel):
    """``BREATHING_SCREEN``: open it, for so long. How it paces the breath is its own business."""

    duration_seconds: int = Field(..., ge=30, le=1_800)


class BreathingDone(BaseModel):
    """It is closed again."""

    elapsed_seconds: float = Field(..., ge=0)
    completed: bool = Field(..., description="It was open until its time was over")


# -- Claude -----------------------------------------------------------------


class CostResponse(BaseModel):
    """``COST_RESPONSE``: what Claude has cost in the last 24 hours."""

    spent_usd: float = Field(..., ge=0)
    limit_usd: float | None = Field(None, gt=0, description="Null is no limit")
    one_more_fits: bool = Field(
        True, description="Another request of the usual size can be paid, whatever it costs"
    )
    provider: str = Field(..., description="Through whom Claude is asked")
    model: str


class TestProviderRequest(BaseModel):
    """``TEST_PROVIDER``"""

    provider: Literal["bedrock", "vertex", "direct"]


class TestProviderResult(BaseModel):
    """``TEST_PROVIDER_RESULT``"""

    provider: str
    ok: bool = Field(..., description="Claude could be asked now")
    error: str | None = Field(None, description="Why not, in one word")
    key: (
        Literal["works", "refused", "workspace_missing", "account_limit", "no_answer", "unknown"]
        | None
    ) = Field(
        None,
        description="What the provider has said last to the key that is there: to the key itself"
        " after it was kept, or to a request. Workspace missing: it is for a whole organization, and"
        " works only for a single workspace. Account limit: the account behind it has no money left,"
        " or has reached a limit of its own. Unknown: the provider has no such question, and the"
        " first request will show it. Nothing: it was not asked anything yet",
    )


# -- the camera --------------------------------------------------------------


class CameraAct(BaseModel):
    """``CAMERA_ACT``: somebody wants something of the camera, or has had enough of it.

    ``look``: the pulse and the breathing of the next minute. ``breath``: their own breath as
    it happens, for the breathing screen. Whoever leaves has had enough of it too.
    """

    what: Literal["look", "breath"]
    on: bool


class Measured(BaseModel):
    """The pulse or the breathing, so many a minute, or why it could not be read."""

    value: float | None = None
    sure: float = Field(0.0, ge=0, le=1)
    witnessed: bool = Field(False, description="An earlier look had nearly the same pulse")
    why: str = Field("", description="A few words, if there is no value: 'too dark'")


class LookView(BaseModel):
    """``LOOK_VIEW``: how it stands with the look that somebody has asked for.

    With nothing in it the camera is closed, and nothing came of it.
    """

    until: int | None = Field(
        None, description="Unix milliseconds. The camera is open, and closes then"
    )
    at: int | None = Field(None, description="It is over since then, and this came of it")
    pulse: Measured = Measured()
    breathing: Measured = Measured()
    refused: str = Field(
        "", description="Why the camera was not opened, or had to close: 'you are on a call'"
    )
    by_macos: bool = Field(
        False, description="macOS does not allow it. That can be changed in System Settings"
    )


class BreathPoint(BaseModel):
    """How far somebody had breathed in at one moment."""

    at: float = Field(
        ..., description="Seconds, on the clock of this Mac that goes on while it sleeps"
    )
    height: float | None = Field(
        ..., description="About 1 at the top of a breath and -1 at the bottom. Null: not to be seen"
    )


class Breath(BaseModel):
    """``BREATH``: what the camera has seen since the last one, five times a second, to the
    window that has asked for it."""

    points: list[BreathPoint] = Field(default_factory=list)
    pulse: float | None = Field(None, description="The last one that was sure, so many a minute")
    over: bool = Field(False, description="The camera is closed, and nothing comes any more")
    pulse_before: float | None = Field(None, description="At the beginning, once it is over")
    pulse_after: float | None = Field(None, description="At the end")
    refused: str = Field("", description="Why it is over, or never began: 'the lid is closed'")
    by_macos: bool = False


# -- Diagnostics -------------------------------------------------------------


class StateWatch(BaseModel):
    """``STATE_WATCH``: somebody looks at Diagnostics now, or does not any more."""

    on: bool


PageName = Literal["today", "days", "went", "focus", "interruptions"]


class PageWatch(BaseModel):
    """``PAGE_WATCH``: somebody looks at this page now, or does not any more.

    ``today`` is whatever shows the day, in a browser or an editor as well, and ``went`` the list of
    what went to Claude. As long as one of these or ``days`` is seen, Cortex looks every five seconds
    whether others can see it too, and the document of the day says so. The other two are only told
    to the desktop, and only while they are seen.
    """

    page: PageName
    on: bool


class StoreHealth(BaseModel):
    """Whether what Cortex remembers can still be read and written."""

    degraded: bool = Field(False, description="The last attempt has failed")
    set_aside: int = Field(
        0, ge=0, description="Suggestions whose stored rows were damaged and are not believed"
    )


class Happened(BaseModel):
    """Something that has happened in Cortex. It names no page, no file and no person."""

    at: int = Field(..., description="Unix milliseconds")
    text: str = Field(..., description="'Chrome has connected.'")


class StateUpdatePayload(BaseModel):
    """``STATE_UPDATE``: what Diagnostics shows, to whoever has asked for it.

    It comes at once, whenever something in it is another, and otherwise every five seconds:
    a window that hears nothing for longer knows that something is wrong.
    """

    store: StoreHealth
    connected_clients: list[str] = Field(..., description="The kinds of programs that are there")
    happened: list[Happened] = Field(
        default_factory=list, description="Since Cortex was started, the latest first"
    )


class Program(BaseModel):
    """One program that is connected."""

    kind: Literal["chrome", "edge", "vscode"]
    name: str = Field("", description="Which one of its kind it says it is: 'Cursor'")


class Connected(BaseModel):
    """``CONNECTED``: every program that is connected now, whenever one comes or goes."""

    programs: list[Program]


__all__ = [
    "Breath",
    "BreathPoint",
    "BreathingDone",
    "BreathingScreen",
    "CameraAct",
    "Connected",
    "CostResponse",
    "DaysRequest",
    "Happened",
    "LookView",
    "Measured",
    "Program",
    "SessionsReply",
    "SessionsRequest",
    "StateUpdatePayload",
    "StateWatch",
    "StoreHealth",
    "TestProviderRequest",
    "TestProviderResult",
    "WentRequest",
]
