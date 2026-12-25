"""Which letter goes to whom, and what is remembered of it."""

from __future__ import annotations

from typing import Any

import pytest

from cortex.apps.desktop_shell import mistakes
from cortex.apps.desktop_shell.app.engine import Standing
from cortex.apps.desktop_shell.app.presenter import Latest, News, NoAnswer, Presenter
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
    FocusView,
    PauseAct,
    RequestAct,
    RequestView,
    SaidAct,
    SpokenView,
    SuggestionAct,
)
from cortex.libs.schemas.ws_message_types import MessageType
from cortex.scripts.desktop_scenes import documents
from cortex.tests.unit.desktop.played_engine import PlayedEngine

FOR_OTHERS = {
    **dict.fromkeys(
        ("AUTH", "AUTH_PROOF", "AUTH_OK", "PROTOCOL_ERROR", "IDENTIFY"),
        "the app runs in the process of the daemon",
    ),
    **dict.fromkeys(
        ("INTERVENTION_APPLY", "INTERVENTION_RESTORE", "INTERVENTION_RECEIPT",
         "INTERVENTION_TRANSACTION_STATE", "INTERVENTION_RECEIPT_REJECTED", "CONTEXT_REQUEST",
         "CONTEXT_RESPONSE", "WORKSPACE_REPORT", "FORGET_EVERYTHING", "FORGET_DAYS", "ACTIVITY_SYNC",
         "LEETCODE_CONTEXT_UPDATE", "IN_FRONT", "STEP"),
        "between Cortex and a browser or an editor",
    ),
    "SHUTDOWN": "the app ends the daemon itself",
}  # fmt: skip
"""What the app never hears and never says, and why."""


@pytest.fixture
def engine() -> PlayedEngine:
    return PlayedEngine()


@pytest.fixture
def cortex(engine: PlayedEngine) -> Presenter:
    return Presenter(engine)  # type: ignore[arg-type]


def day(**other: Any) -> dict[str, Any]:
    return {**documents("day")["two Macs"], **other}


def broken(_: object) -> None:
    raise RuntimeError("planted")


planted = pytest.mark.usefixtures("meant")


# -- every letter has a place -----------------------------------------------


def test_every_letter_there_is_goes_somewhere(engine: PlayedEngine, cortex: Presenter) -> None:
    """Whoever adds one says here what the app does with it."""

    says = {
        MessageType.GOAL_SET, MessageType.PAUSE_ACT, MessageType.PICK_UP_ACT,
        MessageType.SUGGESTION_ACT, MessageType.SETTINGS_SYNC, MessageType.REQUEST_DAYS,
        MessageType.REQUEST_SESSIONS, MessageType.REQUEST_ACT, MessageType.REQUEST_CLAUDE,
        MessageType.CAMERA_ACT, MessageType.STATE_WATCH, MessageType.PAGE_WATCH,
        MessageType.SAID_ACT, MessageType.SPEAK_ACT, MessageType.FORGET_FOCUS, MessageType.MAC_NEWS,
        MessageType.REQUEST_WENT,
    }  # fmt: skip
    hears = set(cortex.letters)
    answers = {MessageType.SESSIONS, MessageType.WENT_VIEW}
    others = {MessageType(name) for name in FOR_OTHERS}
    assert hears | says | answers | others == set(MessageType)
    assert not others & (hears | says | answers)
    assert not answers & hears, "they come to whoever has asked, and to nobody else"

    cortex.set_goal("Owls")
    cortex.pause(PauseAct(kind="pause", minutes=15))
    cortex.pick_up(("a", "b"))
    cortex.press(SuggestionAct(id="s", act="do", step_ids=("1",), request_id="r"))
    cortex.change({"change": {"look_if_there": True}})
    cortex.ask_for_days("", lambda _: None)
    cortex.ask_for_sessions("2026-12-22", lambda _: None)
    cortex.press_request(RequestAct(act="show"))
    cortex.ask_about_claude()
    cortex.show_the_camera(on=True)
    cortex.watch(True)
    cortex.tell_of_this_mac(MacNews(what="is awake"))
    cortex.watch_page("focus", on=True)
    cortex.say_how_it_was(SaidAct(word="hard"))
    cortex.speak_again("adrift")
    cortex.forget_focus(lambda gone: None)
    cortex.ask_what_went(lambda _: None, forget=True)
    assert {about for about, _ in engine.said} == {about.value for about in says}


def test_what_is_pressed_says_what_was_meant(engine: PlayedEngine, cortex: Presenter) -> None:
    cortex.pick_up(("a", "b"))
    cortex.pick_up(("a",), tomorrow=True)
    cortex.ask_for_days("2026-12-01", lambda _: None)
    cortex.show_the_camera(on=False, breathing=True)
    [(_, here), (_, tomorrow), (_, days), (_, camera)] = engine.said
    assert (here["ids"], here["tomorrow"], tomorrow["tomorrow"]) == (["a", "b"], False, True)
    assert here["request_id"] != tomorrow["request_id"], "two presses are two"
    assert days == {"before": "2026-12-01"}
    assert camera == {"what": "breath", "on": False}


# -- documents ----------------------------------------------------------------


def test_who_comes_later_hears_the_last_one(engine: PlayedEngine, cortex: Presenter) -> None:
    early: list[DayView] = []
    cortex.day.follow(early.append)
    for title in ("one", "two"):
        engine.heard.emit("DAY_VIEW", day(title=title), None)
    late: list[DayView] = []
    cortex.day.follow(late.append)
    engine.heard.emit("DAY_VIEW", day(title="three"), None)
    assert [view.title for view in early] == ["one", "two", "three"]
    assert [view.title for view in late] == ["two", "three"]


def test_a_request_to_claude_is_kept_nowhere(engine: PlayedEngine, cortex: Presenter) -> None:
    """Every word of it is somebody's own business. Whoever wants to read one asks for it."""

    seen: list[RequestView] = []
    cortex.requests.follow(seen.append)
    engine.heard.emit("REQUEST_VIEW", documents("request")["shown"], None)
    assert [view.phase for view in seen] == ["shown"]
    late: list[RequestView] = []
    cortex.requests.follow(late.append)
    assert "parser.py" in seen[0].words and "parser.py" not in repr(vars(cortex))
    assert late == []


def test_a_page_that_is_seen_later_shows_how_it_stands(engine: PlayedEngine, cortex: Presenter) -> None:
    engine.heard.emit("FOCUS_VIEW", documents("focus")["said so"], None)
    engine.heard.emit("SPOKEN_VIEW", documents("spoken")["silent about one"], None)
    focus: list[FocusView] = []
    spoken: list[SpokenView] = []
    cortex.focus.follow(focus.append)
    cortex.spoken.follow(spoken.append)
    assert focus[0].how is not None and focus[0].how.said is not None
    assert [silence.reason for silence in spoken[0].silent] == ["adrift"]


def test_nothing_of_a_cortex_that_has_gone_is_shown_again(engine: PlayedEngine, cortex: Presenter) -> None:
    engine.heard.emit("DAY_VIEW", day(), None)
    engine.heard.emit("FOCUS_VIEW", documents("focus")["said so"], None)
    engine.heard.emit("SPOKEN_VIEW", documents("spoken")["silent about one"], None)
    engine.heard.emit("MACS_VIEW", documents("macs")["linked"], None)
    engine.heard.emit("CONNECTED", {"programs": [{"kind": "chrome"}]}, None)
    engine.heard.emit("LOOK_VIEW", {"open": True}, None)
    engine.heard.emit("SUGGESTION_VIEW", documents("suggestion")["proposed"], None)
    engine.heard.emit("CLAUDE_VIEW", documents("claude")["it goes ahead"], None)
    engine.stands.emit(Standing("stopping"))
    late: list[object] = []
    for latest in (
        cortex.day, cortex.company, cortex.focus, cortex.spoken, cortex.macs, cortex.look, cortex.suggestion,
        cortex.claude,
    ):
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


def test_an_older_letter_is_no_news(engine: PlayedEngine, cortex: Presenter) -> None:
    """Also for a window that is built after it has come. A new Cortex may count from anywhere."""

    early: list[DayView] = []
    cortex.day.follow(early.append)
    for rev, title in ((10, "the new one"), (9, "the old one"), (10, "the new one, once more")):
        engine.heard.emit("DAY_VIEW", day(rev=rev, title=title), None)
    late: list[DayView] = []
    cortex.day.follow(late.append)
    assert [view.title for view in early] == ["the new one", "the new one, once more"]
    assert [view.title for view in late] == ["the new one, once more"]
    engine.stands.emit(Standing("stopped"))
    engine.heard.emit("DAY_VIEW", day(rev=1, title="another Cortex"), None)
    assert early[-1].title == late[-1].title == "another Cortex"


# -- one who fails ------------------------------------------------------------


@planted
def test_one_who_fails_takes_nobody_along(engine: PlayedEngine, cortex: Presenter) -> None:
    """The menu comes before every page. If it cannot draw a day, they still can."""

    days: list[str] = []
    stood: list[str] = []
    cortex.day.follow(broken)
    cortex.day.follow(lambda view: days.append(view.title))
    cortex.standing.follow(broken)
    cortex.standing.follow(lambda now: stood.append(now.running))
    engine.heard.emit("DAY_VIEW", day(title="one"), None)
    engine.stands.emit(Standing("stopped"))
    assert days == ["one"] and stood == ["running", "stopped"]


@planted
def test_who_has_asked_and_fails_keeps_nobody_from_hearing_of_the_end(
    engine: PlayedEngine, cortex: Presenter
) -> None:
    others: list[object] = []
    stood: list[str] = []
    cortex.standing.follow(lambda now: stood.append(now.running))
    for then in (broken, others.append):
        cortex.ask(MessageType.REQUEST_DAYS, DaysRequest(before=None), DaysView, then)
    engine.stands.emit(Standing("stopped"))
    assert others == [NoAnswer.GONE] and stood[-1] == "stopped"


@planted
def test_a_mistake_is_written_down_once_and_counted_each_time(
    engine: PlayedEngine, cortex: Presenter, caplog: pytest.LogCaptureFixture
) -> None:
    """The log is read by somebody who wants to know what is wrong, and a day comes every minute."""

    def also_broken(_: object) -> None:
        raise KeyError("planted")

    before = mistakes.how_many()
    cortex.day.follow(broken)
    cortex.day.follow(also_broken)
    for title in ("one", "two", "three"):
        engine.heard.emit("DAY_VIEW", day(title=title), None)
    written = [record for record in caplog.records if record.exc_info]
    assert mistakes.how_many() - before == 6
    assert len(written) == 2
    assert all("planted" in str(record.exc_info[1]) for record in written if record.exc_info)


@planted
def test_a_breath_that_cannot_be_shown_is_answered(engine: PlayedEngine, cortex: Presenter) -> None:
    """Cortex would wait for that answer for as long as the break lasts."""

    cortex.breathe = broken  # type: ignore[assignment]
    engine.heard.emit("BREATHING_SCREEN", {"duration_seconds": 300}, "ask_1")
    assert engine.said == [("BREATHING_SCREEN", {"elapsed_seconds": 0, "completed": False})]


def test_what_nobody_knows_costs_nothing(
    engine: PlayedEngine, cortex: Presenter, caplog: pytest.LogCaptureFixture
) -> None:
    told: list[Connected] = []
    cortex.company.follow(told.append)
    engine.heard.emit("STEP", {}, None)
    engine.heard.emit("CONNECTED", {"programs": [{"kind": "vscode", "name": "Cursor"}]}, None)
    assert "STEP" in caplog.text
    assert told[-1].programs == [Program(kind="vscode", name="Cursor")]


# -- questions ----------------------------------------------------------------


def test_the_answer_goes_to_who_has_asked_and_to_nobody_else(engine: PlayedEngine, cortex: Presenter) -> None:
    mine: list[DaysView | NoAnswer] = []
    theirs: list[DaysView | NoAnswer] = []
    unasked: list[DaysView] = []
    cortex.ask_for_days("", theirs.append)
    cortex.ask_for_days("", mine.append)
    cortex.days.follow(unasked.append)
    engine.heard.emit("DAYS_VIEW", {"before": "2026-12-01"}, engine.names[1][0])
    assert mine == [DaysView(before="2026-12-01")] and theirs == unasked == []


def test_days_that_are_told_anew_are_nobodys_answer(engine: PlayedEngine, cortex: Presenter) -> None:
    """Somebody has said something about one of them."""

    mine: list[DaysView | NoAnswer] = []
    unasked: list[DaysView] = []
    cortex.ask_for_days("", mine.append)
    cortex.days.follow(unasked.append)
    engine.heard.emit("DAYS_VIEW", {"before": "2026-12-01"}, None)
    assert unasked == [DaysView(before="2026-12-01")] and mine == []


def test_who_has_asked_always_hears_something(
    engine: PlayedEngine, cortex: Presenter, caplog: pytest.LogCaptureFixture
) -> None:
    mine: list[DaysView | NoAnswer] = []

    def ask() -> None:
        cortex.ask(MessageType.REQUEST_DAYS, DaysRequest(before=None), DaysView, mine.append)

    ask()
    engine.heard.emit("ERROR", {"code": "no_answer", "detail": "it could not be carried out"}, engine.names[-1][0])
    assert mine == [NoAnswer.FAILED], "Cortex was there, and could not do it"
    ask()
    engine.stands.emit(Standing("stopped"))
    assert mine[1:] == [NoAnswer.GONE], "it was asked, and is gone"
    engine.there = False
    ask()
    assert mine[2:] == [NoAnswer.GONE], "it was not there in the first place"
    engine.heard.emit("DAYS_VIEW", {}, engine.names[-1][0])
    assert len(mine) == 3, "once, and no more"
    assert not caplog.records, "an answer that comes too late is no trouble"


@planted
def test_an_answer_that_nobody_can_read_is_one_all_the_same(
    engine: PlayedEngine, cortex: Presenter, caplog: pytest.LogCaptureFixture
) -> None:
    mine: list[DaysView | NoAnswer] = []
    cortex.ask(MessageType.REQUEST_DAYS, DaysRequest(before=None), DaysView, mine.append)
    engine.heard.emit("DAYS_VIEW", {"days": "the letter to Anna"}, engine.names[-1][0])
    assert mine == [NoAnswer.FAILED]
    assert "DaysView" in caplog.text and "Anna" not in caplog.text, "never what was said"


def test_an_error_that_nobody_has_asked_for_is_written_down(
    engine: PlayedEngine, cortex: Presenter, caplog: pytest.LogCaptureFixture
) -> None:
    before = mistakes.how_many()
    engine.heard.emit("ERROR", {"code": "no_answer", "detail": "it makes no sense"}, None)
    assert "it makes no sense" in caplog.text
    assert mistakes.how_many() == before, "Cortex has counted that itself"


def test_who_tells_of_this_mac_hears_when_all_is_done(engine: PlayedEngine, cortex: Presenter) -> None:
    done: list[str] = []
    cortex.tell_of_this_mac(MacNews(what="falls asleep"), lambda: done.append("asleep"))
    assert engine.said == [("MAC_NEWS", {"what": "falls asleep"})] and done == []
    engine.heard.emit("MAC_NEWS", {"what": "falls asleep"}, engine.names[0][0])
    assert done == ["asleep"]
    cortex.tell_of_this_mac(MacNews(what="falls asleep"), lambda: done.append("not done"))
    engine.heard.emit("ERROR", {"code": "no_answer", "detail": "it could not be carried out"}, engine.names[1][0])
    assert done == ["asleep", "not done"], "whoever waits for it can go on"
    engine.there = False
    cortex.tell_of_this_mac(MacNews(what="falls asleep"), lambda: done.append("nobody there"))
    assert done[2:] == ["nobody there"], "macOS does not wait for nobody"


def test_whoever_wants_it_forgotten_hears_whether_it_is(engine: PlayedEngine, cortex: Presenter) -> None:
    heard: list[bool] = []
    cortex.forget_focus(heard.append)
    engine.heard.emit("FORGET_FOCUS", {"forgotten": True}, engine.names[-1][0])
    cortex.forget_focus(heard.append)
    engine.heard.emit("FORGET_FOCUS", {"forgotten": False}, engine.names[-1][0])
    cortex.forget_focus(heard.append)
    engine.heard.emit("ERROR", {"code": "no_answer", "detail": "it could not be carried out"}, engine.names[-1][0])
    engine.there = False
    cortex.forget_focus(heard.append)
    assert heard == [True, False, False, False]


def test_cortex_asks_for_the_breathing_screen(engine: PlayedEngine, cortex: Presenter) -> None:
    asked: list[BreathingScreen] = []

    def breathe(screen: BreathingScreen) -> BreathingDone:
        asked.append(screen)
        return BreathingDone(elapsed_seconds=300, completed=True)

    cortex.breathe = breathe
    engine.heard.emit("BREATHING_SCREEN", {"duration_seconds": 300}, "ask_1")
    assert asked[0].duration_seconds == 300
    assert engine.said == [("BREATHING_SCREEN", {"elapsed_seconds": 300, "completed": True})]
    assert engine.names == [(None, "ask_1")]
