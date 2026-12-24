"""Which letter goes to whom, and what is remembered of it."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pytest
from PySide6.QtCore import QObject, Signal

from cortex.apps.desktop_shell.app.engine import Standing
from cortex.apps.desktop_shell.app.presenter import Latest, News, Presenter
from cortex.libs.schemas.realtime import (
    BreathingDone,
    BreathingScreen,
    Connected,
    DaysRequest,
    MacNews,
    Program,
)
from cortex.libs.schemas.views import (
    DaysView,
    DayView,
    FindingAct,
    FocusView,
    PauseAct,
    SaidAct,
    SpokenView,
    SuggestionAct,
)
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.scripts.desktop_scenes import documents

FOR_OTHERS = {
    **dict.fromkeys(
        ("AUTH", "AUTH_OK", "PROTOCOL_ERROR", "IDENTIFY"), "the app runs in the process of the daemon"
    ),
    **dict.fromkeys(
        ("INTERVENTION_APPLY", "INTERVENTION_RESTORE", "INTERVENTION_RECEIPT",
         "INTERVENTION_TRANSACTION_STATE", "INTERVENTION_RECEIPT_REJECTED", "CONTEXT_REQUEST",
         "CONTEXT_RESPONSE", "WORKSPACE_REPORT", "FORGET_EVERYTHING", "ACTIVITY_SYNC",
         "LEETCODE_CONTEXT_UPDATE", "IN_FRONT", "STEP"),
        "between Cortex and a browser or an editor",
    ),
    "SHUTDOWN": "the app ends the daemon itself",
    "ERROR": "nobody sends it",
}  # fmt: skip
"""What the app never hears and never says, and why."""


class Engine(QObject):
    """Writes down what is said."""

    stands = Signal(object)
    heard = Signal(str, object, object)

    def __init__(self) -> None:
        super().__init__()
        self.now = Standing("running")
        self.there = True
        self.said: list[tuple[str, dict[str, Any]]] = []
        self.names: list[tuple[str | None, str | None]] = []

    def say(
        self, about: MessageType, payload: Mapping[str, Any], *, name: str | None = None,
        answers: str | None = None,
    ) -> bool:
        if self.there:
            self.said.append((about.value, dict(payload)))
            self.names.append((name, answers))
        return self.there


@pytest.fixture
def engine() -> Engine:
    return Engine()


@pytest.fixture
def cortex(engine: Engine) -> Presenter:
    return Presenter(engine)  # type: ignore[arg-type]


def day(**other: Any) -> dict[str, Any]:
    return {**documents("day")["two Macs"], **other}


# -- every letter has a place -----------------------------------------------


def test_every_letter_there_is_goes_somewhere(engine: Engine, cortex: Presenter) -> None:
    """Whoever adds one says here what the app does with it."""

    says = {
        MessageType.GOAL_SET, MessageType.PAUSE_ACT, MessageType.PICK_UP_ACT,
        MessageType.SUGGESTION_ACT, MessageType.SETTINGS_SYNC, MessageType.REQUEST_DAYS,
        MessageType.REQUEST_SESSIONS, MessageType.COST_REQUEST, MessageType.TEST_PROVIDER,
        MessageType.CAMERA_ACT, MessageType.STATE_WATCH, MessageType.PAGE_WATCH,
        MessageType.SAID_ACT, MessageType.FINDING_ACT, MessageType.SPEAK_ACT,
        MessageType.FORGET_FOCUS, MessageType.MAC_NEWS,
    }  # fmt: skip
    hears = set(cortex.letters)
    others = {MessageType(name) for name in FOR_OTHERS}
    assert hears | says | others == set(MessageType)
    assert not others & (hears | says)

    cortex.set_goal("Owls")
    cortex.pause(PauseAct(kind="pause", minutes=15))
    cortex.pick_up(("a", "b"))
    cortex.press(SuggestionAct(id="s", act="do", step_ids=("1",), request_id="r"))
    cortex.change({"change": {"breaks": True}})
    cortex.ask_for_days()
    cortex.ask_for_sessions("2026-12-22")
    cortex.ask_what_was_spent()
    cortex.ask_whether_ready("direct")
    cortex.show_the_camera(on=True)
    cortex.watch(True)
    cortex.tell_of_this_mac(MacNews(what="is awake"))
    cortex.watch_page("focus", on=True)
    cortex.say_how_it_was(SaidAct(word="hard"))
    cortex.act_on_finding(FindingAct(id="hours:9-11:found", act="keep"))
    cortex.speak_again("adrift")
    cortex.forget_focus(lambda gone: None)
    assert {about for about, _ in engine.said} == {about.value for about in says}


def test_what_is_pressed_says_what_was_meant(engine: Engine, cortex: Presenter) -> None:
    cortex.pick_up(("a", "b"))
    cortex.pick_up(("a",), tomorrow=True)
    cortex.ask_for_days("2026-12-01")
    cortex.show_the_camera(on=False, breathing=True)
    [(_, here), (_, tomorrow), (_, days), (_, camera)] = engine.said
    assert (here["ids"], here["tomorrow"], tomorrow["tomorrow"]) == (["a", "b"], False, True)
    assert here["request_id"] != tomorrow["request_id"], "two presses are two"
    assert days == {"before": "2026-12-01"}
    assert camera == {"what": "breath", "on": False}


# -- documents ----------------------------------------------------------------


def test_who_comes_later_hears_the_last_one(engine: Engine, cortex: Presenter) -> None:
    early: list[DayView] = []
    cortex.day.follow(early.append)
    for title in ("one", "two"):
        engine.heard.emit("DAY_VIEW", day(title=title), None)
    late: list[DayView] = []
    cortex.day.follow(late.append)
    engine.heard.emit("DAY_VIEW", day(title="three"), None)
    assert [view.title for view in early] == ["one", "two", "three"]
    assert [view.title for view in late] == ["two", "three"]


def test_an_answer_is_not_told_to_who_comes_later(engine: Engine, cortex: Presenter) -> None:
    """Whoever wants the days asks for them, and gets them as they are then."""

    engine.heard.emit("DAYS_VIEW", {}, None)
    late: list[DaysView] = []
    cortex.days.follow(late.append)
    assert late == []


def test_a_page_that_is_seen_later_shows_how_it_stands(engine: Engine, cortex: Presenter) -> None:
    engine.heard.emit("FOCUS_VIEW", documents("focus")["said so"], None)
    engine.heard.emit("SPOKEN_VIEW", documents("spoken")["silent about one"], None)
    focus: list[FocusView] = []
    spoken: list[SpokenView] = []
    cortex.focus.follow(focus.append)
    cortex.spoken.follow(spoken.append)
    assert focus[0].hard is not None and focus[0].hard.said
    assert [silence.reason for silence in spoken[0].silent] == ["adrift"]


def test_nothing_of_a_cortex_that_has_gone_is_shown_again(engine: Engine, cortex: Presenter) -> None:
    engine.heard.emit("DAY_VIEW", day(), None)
    engine.heard.emit("FOCUS_VIEW", documents("focus")["said so"], None)
    engine.heard.emit("SPOKEN_VIEW", documents("spoken")["silent about one"], None)
    engine.heard.emit("MACS_VIEW", documents("macs")["linked"], None)
    engine.heard.emit("CONNECTED", {"programs": [{"kind": "chrome"}]}, None)
    engine.stands.emit(Standing("stopping"))
    late: list[object] = []
    for latest in (cortex.day, cortex.company, cortex.focus, cortex.spoken, cortex.macs):
        latest.follow(late.append)
    assert late == []
    cortex.standing.follow(late.append)
    assert late == [Standing("stopping")]


def test_who_has_gone_hears_nothing_more() -> None:
    news: News[int] = News()
    heard: list[int] = []
    end = news.follow(heard.append)
    news.tell(1)
    end()
    end()
    news.tell(2)
    assert heard == [1]


def test_somebody_may_go_while_the_others_are_told() -> None:
    news: Latest[int] = Latest()
    heard: list[str] = []
    ends: list[Any] = []

    def goes(number: int) -> None:
        heard.append(f"first {number}")
        ends[0]()

    ends.append(news.follow(goes))
    news.follow(lambda number: heard.append(f"second {number}"))
    news.tell(1)
    news.tell(2)
    assert heard == ["first 1", "second 1", "second 2"]


def test_what_nobody_knows_costs_nothing(
    engine: Engine, cortex: Presenter, caplog: pytest.LogCaptureFixture
) -> None:
    told: list[Connected] = []
    cortex.company.follow(told.append)
    engine.heard.emit("STEP", {}, None)
    engine.heard.emit("CONNECTED", {"programs": [{"kind": "vscode", "name": "Cursor"}]}, None)
    assert "STEP" in caplog.text
    assert told[-1].programs == [Program(kind="vscode", name="Cursor")]


# -- questions ----------------------------------------------------------------


def test_the_answer_goes_to_who_has_asked_and_to_nobody_else(engine: Engine, cortex: Presenter) -> None:
    mine: list[DaysView | None] = []
    everybody: list[DaysView] = []
    cortex.days.follow(everybody.append)
    cortex.ask(MessageType.REQUEST_DAYS, DaysRequest(before=None), DaysView, mine.append)
    [(name, _)] = engine.names
    engine.heard.emit("DAYS_VIEW", {"quiet": [9, 11]}, name)
    engine.heard.emit("DAYS_VIEW", {}, None)
    assert [view.quiet if view else None for view in mine] == [(9, 11)]
    assert [view.quiet for view in everybody] == [None]


def test_who_has_asked_always_hears_something(engine: Engine, cortex: Presenter) -> None:
    mine: list[DaysView | None] = []

    def ask() -> None:
        cortex.ask(MessageType.REQUEST_DAYS, DaysRequest(before=None), DaysView, mine.append)

    ask()
    engine.heard.emit("DAYS_VIEW", {}, engine.names[-1][0])
    assert mine == [None], "Cortex could not find anything out"
    ask()
    engine.stands.emit(Standing("stopped"))
    assert mine == [None, None], "Cortex has gone"
    engine.there = False
    ask()
    assert mine == [None, None, None], "it was not there in the first place"
    engine.heard.emit("DAYS_VIEW", {"quiet": [9, 11]}, engine.names[-1][0])
    assert len(mine) == 3, "once, and no more"


def test_who_tells_of_this_mac_hears_when_all_is_done(engine: Engine, cortex: Presenter) -> None:
    done: list[str] = []
    cortex.tell_of_this_mac(MacNews(what="falls asleep"), lambda: done.append("asleep"))
    assert engine.said == [("MAC_NEWS", {"what": "falls asleep"})] and done == []
    engine.heard.emit("MAC_NEWS", {"what": "falls asleep"}, engine.names[0][0])
    assert done == ["asleep"]
    engine.there = False
    cortex.tell_of_this_mac(MacNews(what="falls asleep"), lambda: done.append("nobody there"))
    assert done == ["asleep", "nobody there"], "macOS does not wait for nobody"


def test_whoever_wants_it_forgotten_hears_whether_it_is(engine: Engine, cortex: Presenter) -> None:
    heard: list[bool] = []
    cortex.forget_focus(heard.append)
    engine.heard.emit("FORGET_FOCUS", {"forgotten": True}, engine.names[-1][0])
    cortex.forget_focus(heard.append)
    engine.heard.emit("FORGET_FOCUS", {}, engine.names[-1][0])
    engine.there = False
    cortex.forget_focus(heard.append)
    assert heard == [True, False, False]


def test_cortex_asks_for_the_breathing_screen(engine: Engine, cortex: Presenter) -> None:
    asked: list[BreathingScreen] = []

    def breathe(screen: BreathingScreen) -> BreathingDone:
        asked.append(screen)
        return BreathingDone(elapsed_seconds=300, completed=True)

    cortex.breathe = breathe
    engine.heard.emit("BREATHING_SCREEN", {"duration_seconds": 300}, "ask_1")
    assert asked[0].duration_seconds == 300
    assert engine.said == [("BREATHING_SCREEN", {"elapsed_seconds": 300, "completed": True})]
    assert engine.names == [(None, "ask_1")]
