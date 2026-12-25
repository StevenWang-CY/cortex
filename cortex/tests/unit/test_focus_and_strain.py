"""What the desktop reads of focus and strain, and what comes of a press on it.

The daemon is real, with everybody in it. A window looks at the two pages, and somebody works in an
editor that says what is in front in it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from cortex.application.clock import FakeClock
from cortex.libs.schemas.views import CameraView, DaysView, FocusView, SpokenView
from cortex.services.presentation.words import LOOKED_ON, Calendar
from cortex.storage.key_value_store import SQLiteKeyValueStore
from cortex.tests.support.mac import Mac
from cortex.tests.support.played import CHROME, CODE, TERMINAL
from cortex.tests.support.programs import Browser, Editor, Tab, until
from cortex.tests.support.socket import settled

MINUTE = 60.0
SAFARI = "com.apple.Safari"
TWO = round(datetime(2026, 12, 22, 14, tzinfo=UTC).timestamp() * 1000)
"""On a Tuesday."""


class Desk(Mac):
    def __init__(self, folder: Path, clock: FakeClock | None = None) -> None:
        super().__init__(
            folder, clock=clock or FakeClock(wall_unix_ms=TWO, mono_ns=10**15), calendar=Calendar(UTC)
        )
        self.editor = Editor(self.clock, "/work/shop/parser.py", repository="github.com/a/shop")

    async def opens(self, page: str = "focus") -> None:
        """Somebody goes to this page of the window."""

        name = {"focus": "FOCUS_VIEW", "camera": "CAMERA_VIEW", "interruptions": "SPOKEN_VIEW"}[page]
        before = len(self.window.told(name))
        self.window.say("PAGE_WATCH", page=page, on=True)
        await self.window.hears(name, before + 1)

    async def works(self, minutes: float) -> None:
        self.editor.comes_to_the_front()
        await self.is_heard()
        await self.passes(minutes * MINUTE)
        await self.is_told()

    async def is_heard(self) -> None:
        """What is in front has said so."""

        await until(lambda: self.parts.programs.word(self.played.front) is not None)

    async def is_told(self) -> None:
        """A few seconds later the pages are looked at again."""

        self.parts.pages.tell()
        await settled()

    @property
    def page(self) -> FocusView:
        return FocusView.model_validate(self.window.told("FOCUS_VIEW")[-1])

    @property
    def camera(self) -> CameraView:
        return CameraView.model_validate(self.window.told("CAMERA_VIEW")[-1])

    @property
    def spoken(self) -> SpokenView:
        return SpokenView.model_validate(self.window.told("SPOKEN_VIEW")[-1])

    async def says(self, word: str, **about: Any) -> DaysView:
        """The person says how it was. Returns the days as they are told anew after that."""

        before = len(self.window.told("DAYS_VIEW"))
        self.window.say("SAID_ACT", word=word, **about)
        return DaysView.model_validate(await self.window.hears("DAYS_VIEW", before + 1))


@pytest.fixture
async def desk(tmp_path: Path) -> AsyncIterator[Desk]:
    desk = Desk(tmp_path)
    await desk.begins(desk.editor)
    yield desk
    await desk.ends()


# -- the page ---------------------------------------------------------------


async def test_it_is_told_while_it_is_seen_and_not_before_or_after(desk: Desk) -> None:
    await desk.works(12)
    assert desk.window.told("FOCUS_VIEW") == []
    await desk.opens()
    assert (desk.page.title, desk.page.on) == ("With one thing since 14:00.", True)
    assert desk.page.text == "", "what it goes by stands at the switch"
    desk.window.say("PAGE_WATCH", page="focus", on=False)
    await until(lambda: not desk.parts.pages._windows["focus"])
    await desk.works(12)
    assert len(desk.window.told("FOCUS_VIEW")) == 1


async def test_only_what_is_new_is_told_again(desk: Desk) -> None:
    await desk.works(12)
    await desk.opens()
    for _ in range(5):
        await desk.works(1)
    assert len(desk.window.told("FOCUS_VIEW")) == 1


@pytest.mark.parametrize(("press", "title"), [
    ({"kind": "pause", "minutes": 60}, "Paused until 15:20."),
    ({"kind": "pause"}, "Paused."),
    ({"kind": "day"}, "Done for today."),
])
async def test_while_nothing_is_measured_it_says_until_when(
    desk: Desk, press: dict[str, Any], title: str
) -> None:
    """In the words that stand on every other page, and at once."""

    await desk.works(20)
    await desk.opens()
    desk.window.say("PAUSE_ACT", **press)
    await until(lambda: desk.page.title == title)
    assert desk.page.text == "Nothing is measured or suggested."
    desk.window.say("PAUSE_ACT", kind="resume")
    await until(lambda: desk.page.title != title)
    assert desk.page.title == "With one thing until 14:20.", "also before anybody has looked again"


async def test_a_window_that_has_gone_is_told_nothing(desk: Desk) -> None:
    await desk.opens()
    await desk.window.goes()
    await until(lambda: not desk.parts.pages._windows["focus"])


async def test_it_says_what_nobody_can_tell_and_why(desk: Desk) -> None:
    await desk.opens()
    assert desk.page.title == "Nothing to say yet."
    desk.played.front = SAFARI
    await desk.passes(2 * MINUTE)
    await desk.is_told()
    assert (desk.page.title, desk.page.silent) == ("Safari doesn’t say what is in it.", "")
    desk.played.front = CHROME
    await desk.passes(MINUTE)
    await desk.is_told()
    assert desk.page.title == "Chrome isn’t connected."
    assert (desk.page.silent, desk.page.connect) == ("", "Connect Chrome")
    desk.played.front = CODE
    await desk.works(12)
    assert desk.page.silent.startswith("Chrome isn’t connected"), "it was in front today"
    desk.played.on_a_call = True
    await desk.passes(MINUTE)
    desk.played.on_a_call = False
    await desk.is_told()
    assert desk.page.title == "You are on a call."


async def test_it_says_which_program_was_silent_since_they_were_with_one_thing(desk: Desk) -> None:
    async def comes_back() -> None:
        """After a break of six minutes, to a program of which too little is known yet."""

        desk.touched = None
        await desk.passes(6 * MINUTE)
        desk.touched, desk.played.front = 5.0, TERMINAL
        await desk.passes(MINUTE)

    await desk.works(30)
    await comes_back()
    await desk.opens()
    assert (desk.page.title, desk.page.text) == (
        "With one thing until 14:30.", "In the last minutes too little was seen."
    )
    desk.played.front = SAFARI
    await desk.passes(15 * MINUTE)
    await comes_back()
    await desk.is_told()
    assert (desk.page.title, desk.page.text) == (
        "With one thing until 14:30.",
        "Since then you were mostly in Safari, which doesn’t say what is in it.",
    ), "and not most of the day, of which half was in the editor"


async def test_in_the_morning_nobody_reads_of_yesterday(desk: Desk) -> None:
    await desk.chooses(look_if_there=True)
    desk.played.front = CHROME
    await desk.passes(2 * MINUTE)
    desk.played.front = CODE
    await desk.works(30)
    desk.touched = None
    await desk.passes(6 * MINUTE)
    await desk.opens()
    assert desk.page.title == "With one thing since 14:02.", "it goes on, however little they touch"
    assert desk.page.silent
    await desk.opens("camera")
    assert desk.camera.text == "It has looked once today, last at 14:36."
    desk.clock.sleep(18 * 3_600_000)
    desk.touched, desk.played.front = 5.0, TERMINAL
    await desk.passes(MINUTE)
    await desk.is_told()
    assert (desk.page.title, desk.page.text) == (
        "Nothing to say yet.", "It takes a few minutes of work."
    )
    assert desk.page.silent == "" and desk.camera.text == "It hasn’t looked today."


async def test_it_says_which_program_was_silent_for_most_of_the_day(desk: Desk) -> None:
    desk.played.front = SAFARI
    await desk.passes(25 * MINUTE)
    desk.touched = None
    await desk.passes(6 * MINUTE)
    desk.touched, desk.played.front = 5.0, TERMINAL
    await desk.passes(MINUTE)
    await desk.opens()
    assert (desk.page.title, desk.page.text) == (
        "Nothing to say yet.", "Most of today was in Safari, which doesn’t say what is in it."
    )


async def test_a_browser_that_nobody_knows_says_no_more_than_safari(desk: Desk) -> None:
    desk.played.others["ai.perplexity.comet"] = "Comet", "pages"
    desk.played.front = "ai.perplexity.comet"
    await desk.passes(12 * MINUTE)
    await desk.opens()
    assert desk.page.title == "Comet doesn’t say what is in it."
    assert (desk.page.silent, desk.page.connect) == ("", ""), "nobody has tried to connect it"
    assert desk.played.asked["about ai.perplexity.comet"] == 1


async def test_whoever_only_passes_by_a_program_is_not_told_to_connect_it(desk: Desk) -> None:
    desk.played.front = CHROME
    await desk.passes(20)
    desk.played.front = CODE
    await desk.works(12)
    await desk.opens()
    assert desk.page.silent == ""


async def test_a_pause_is_there_at_once_and_so_is_its_end(desk: Desk) -> None:
    await desk.works(12)
    await desk.opens()
    await desk.pauses()
    assert desk.page.title == "Paused."
    await desk.passes(8 * MINUTE)
    await desk.is_told()
    assert desk.page.title == "Paused."
    await desk.pauses("resume")
    await desk.works(12)
    assert desk.page.title == "With one thing since 14:20."


async def test_whoever_comes_back_reads_of_the_time_before(desk: Desk) -> None:
    await desk.works(12)
    await desk.opens()
    desk.played.locked = True
    await desk.passes(MINUTE)
    await desk.is_told()
    assert desk.page.title == "With one thing since 14:00."


async def test_while_others_look_it_says_nothing_about_the_person(desk: Desk) -> None:
    await desk.works(12)
    await desk.opens()
    await desk.opens("interruptions")
    desk.played.mirrored = True
    await desk.is_told()
    told = desk.page.model_dump(exclude={"rev", "title", "text", "on"})
    assert (desk.page.title, desk.page.text) == LOOKED_ON
    assert not any(told.values())
    assert (desk.spoken.text, desk.spoken.silent) == ("", ())


async def test_switched_off_it_says_so_and_the_day_has_no_weight(desk: Desk) -> None:
    await desk.works(30)
    await desk.opens()
    assert any(stroke.weight for stroke in desk.parts.today.view().table.strokes)
    await desk.chooses(keyboard_and_mouse=False)
    assert (desk.page.on, desk.page.title, desk.page.how) == (False, "Switched off.", None)
    view = desk.parts.today.view()
    assert not any(stroke.weight for stroke in view.table.strokes)
    assert not any(part.told for part in view.table.parts)
    before = desk.parts.following.estimate.day(0, desk.clock.unix_ms())
    await desk.works(30)
    assert desk.parts.following.estimate.day(0, desk.clock.unix_ms()) == before


# -- a word of the person ---------------------------------------------------


async def test_it_is_hard_going_and_everybody_hears_it_at_once(desk: Desk) -> None:
    await desk.works(30)
    await desk.opens()
    assert desk.page.how is not None and [word.word for word in desk.page.how.answers] == ["easy", "usual", "hard"]
    days = await desk.says("hard")
    row = desk.page.how
    assert row.said is not None and (row.said.word, row.said.label) == ("hard", "Take it back")
    assert row.text == "Hard going, you said at 14:30. That holds until about 16:30."
    [line] = days.days[0].table.underlined
    assert line.text == "hard going, as you said"
    assert 29 * MINUTE < (line.end - line.start) / 1000 <= 30 * MINUTE, "and so was the last half hour"
    assert desk.window.day.table.underlined, "and so does today"
    assert desk.parts.following.going().hard

    days = await desk.says("hard", take_back=True)
    assert desk.page.how is not None and desk.page.how.said is None
    assert days.days[0].table.underlined == ()
    assert not desk.parts.following.going().hard


async def test_easy_and_as_usual_end_what_was_hard_going(desk: Desk) -> None:
    await desk.works(30)
    await desk.opens()
    for word, label in (("easy", "Easy"), ("usual", "As usual")):
        await desk.says("hard")
        assert desk.parts.following.going().hard
        await desk.works(35)
        assert desk.page.how is not None and desk.page.how.said is None and "Hard going" in desk.page.how.text
        await desk.says(word)
        assert not desk.parts.following.going().hard
        assert desk.page.how.said is not None and desk.page.how.text.startswith(f"{label}, you said at ")
        await desk.says(word, take_back=True)
        assert desk.parts.following.going().hard, "and it is as it was before"
        await desk.says("hard", take_back=True)
        await desk.works(125)


async def test_whoever_says_that_it_is_hard_going_is_offered_a_break_sooner(desk: Desk) -> None:
    await desk.works(52)
    assert desk.window.views == []
    await desk.says("hard")
    await desk.works(1)
    assert desk.window.card.title == "Fifty-two minutes without a break."


async def test_a_stretch_was_not_one_thing_after_all(desk: Desk) -> None:
    await desk.works(40)
    desk.played.front = TERMINAL
    await desk.passes(MINUTE)
    [part] = [part for part in desk.parts.today.view().table.parts if part.told]
    assert "with one thing" in part.said
    [answer] = [word for word in part.words if word.word == "not one thing"]
    days = await desk.says(answer.word, start=part.start, end=part.end)
    assert not any("one thing" in part.said for part in days.days[0].table.parts)
    again = await desk.says(answer.word, start=part.start, end=part.end, take_back=True)
    assert any("one thing" in part.said for part in again.days[0].table.parts)


async def test_the_page_takes_their_word_for_it_as_well(desk: Desk) -> None:
    """For as long as that goes on. Of what comes after a break they have said nothing."""

    await desk.works(40)
    await desk.opens()
    [part] = [part for part in desk.parts.today.view().table.parts if part.told]
    about = {"start": part.start, "end": part.end}
    await desk.says("not one thing", **about)
    await desk.works(25)
    assert desk.page.title == "Not with one thing, as you said."
    await desk.says("not one thing", **about, take_back=True)
    await desk.is_told()
    assert desk.page.title == "With one thing since 14:00."
    await desk.says("not one thing", **about)
    desk.touched = None
    await desk.passes(6 * MINUTE)
    desk.touched = 5.0
    await desk.works(12)
    assert desk.page.title == "With one thing since 15:11."


async def test_nobody_can_say_how_tomorrow_was(desk: Desk) -> None:
    now = desk.clock.unix_ms()
    desk.window.say("SAID_ACT", word="hard", start=now + 10**8, end=now + 2 * 10**8)
    desk.window.say("GOAL_SET", title="after that")
    await until(lambda: desk.window.day.title == "after that")
    assert desk.window.told("DAYS_VIEW") == []
    assert desk.parts.following.estimate.day(0, now + 10**9).hard == ()


# -- what became of what was said -------------------------------------------


async def test_a_silent_reason_is_named_and_speaks_again_when_somebody_wants_it(
    desk: Desk,
) -> None:
    helpfulness = desk.daemon.desk.helpfulness
    for number in range(3):
        await helpfulness.shown(f"int_{number}", "adrift")
        await helpfulness.ended(f"int_{number}", "turned_down")
    await desk.opens("interruptions")
    assert desk.spoken.text == "In the last four weeks Cortex spoke three times."
    [silence] = desk.spoken.silent
    assert (silence.reason, silence.label) == ("adrift", "Speak again")
    await desk.chooses(reasons_off=["adrift"])
    assert desk.spoken.silent == (), "what is switched off is not silent"
    await desk.chooses(reasons_off=[])
    desk.window.say("SPEAK_ACT", reason="adrift")
    await until(lambda: desk.spoken.silent == ())
    assert helpfulness.may_say("adrift")


async def test_of_the_minutes_before_the_end_none_is_missing(desk: Desk, tmp_path: Path) -> None:
    """They are written down every few minutes, and once more when Cortex ends."""

    await desk.works(12)
    piece = desk.parts.following.estimate.now().piece
    await desk.parts.write_down()
    await desk.ends()
    again = Desk(tmp_path, desk.clock)
    await again.begins(again.editor)
    assert piece is not None and again.parts.following.estimate.now().piece == piece
    await again.ends()


# -- forgetting ---------------------------------------------------------------


async def test_what_is_known_of_a_day_goes_together_with_the_day(desk: Desk) -> None:
    maintenance, estimate = desk.daemon.home.maintenance, desk.parts.following.estimate
    kept = desk.daemon.config.storage.session_retention_days
    await desk.works(40)
    began = desk.clock.unix_ms()
    desk.clock.sleep((kept + 1) * 24 * 3_600_000)
    await desk.works(40)
    assert len(estimate.day(0, desk.clock.unix_ms() + 1).pieces) == 2
    desk.clock.jump_wall(-24 * 3_600_000)
    await maintenance.enforce_retention()
    assert estimate.day(0, began).pieces, "the day itself is still there"
    desk.clock.jump_wall(24 * 3_600_000)
    await maintenance.enforce_retention()
    assert estimate.day(0, began).pieces == ()
    assert len(estimate.day(0, desk.clock.unix_ms() + 1).pieces) == 1


async def test_forget_what_it_knows_takes_all_of_it_and_leaves_the_days(desk: Desk) -> None:
    await desk.works(40)
    await desk.says("hard")
    for number in range(3):
        await desk.daemon.desk.helpfulness.shown(f"int_{number}", "adrift")
        await desk.daemon.desk.helpfulness.ended(f"int_{number}", "turned_down")
    await desk.parts.breaks.offered()
    stays = desk.parts.today.view().table.strokes
    name = desk.parts.names.digest("github.com/a/shop")
    desk.window.say("FORGET_FOCUS", "question_1")
    assert await desk.window.hears("FORGET_FOCUS") == {"forgotten": True}
    told = desk.parts.following.estimate.day(0, desk.clock.unix_ms() + 1)
    assert (told.fives, told.pieces, told.hard) == ((), (), ())
    assert desk.parts.following.their_word() is None
    assert desk.parts.names.digest("github.com/a/shop") != name
    assert desk.daemon.desk.helpfulness.may_say("adrift")
    learned = SQLiteKeyValueStore(desk.daemon.home.database, clock=desk.clock)
    assert await learned.get_json("breaks") == {"offers": [], "rested": 0}
    after = desk.parts.today.view().table.strokes
    assert [(s.start, s.end) for s in after] == [(s.start, s.end) for s in stays]
    assert not any(stroke.weight for stroke in after)
    for table in ("fives", "pieces", "hard", "said"):
        [(rows,)] = await desk.daemon.home.database.read(
            lambda c, table=table: list(c.execute(f"SELECT count(*) FROM estimate_{table}"))
        )  # fmt: skip
        assert rows == 0, table


async def test_a_browser_has_no_business_with_any_of_this(desk: Desk) -> None:
    for about, said in (
        ("PAGE_WATCH", {"page": "focus", "on": True}), ("SAID_ACT", {"word": "hard"}),
        ("FORGET_FOCUS", {}), ("SPEAK_ACT", {"reason": "adrift"}),
    ):  # fmt: skip
        desk.editor.say(about, **said)
    desk.editor.say("GOAL_SET", title="after that")
    await until(lambda: desk.window.day.title == "after that")
    assert desk.editor.told("FOCUS_VIEW") == desk.editor.told("FORGET_FOCUS") == []
    assert desk.parts.following.their_word() is None


# -- whether somebody is there --------------------------------------------------


async def test_a_glance_keeps_whoever_reads_from_being_taken_for_an_empty_chair(
    desk: Desk,
) -> None:
    browser = Browser(desk.clock, Tab(1, "A paper", "https://arxiv.org/abs/1", "paper"))
    await desk.comes(browser)
    desk.played.front = CHROME
    browser.comes_to_the_front("A paper")
    await desk.is_heard()
    desk.touched = 5.0
    await desk.passes(12 * MINUTE)
    await desk.chooses(look_if_there=True)
    desk.touched = None
    await desk.passes(10 * MINUTE)
    assert desk.eyes.uses == ["glance", "glance"]
    assert desk.parts.following.estimate.now().deep, "they have read all the while"
    [stay] = desk.parts.today.stays()
    assert desk.clock.unix_ms() - stay.end < 4 * MINUTE * 1000, "and the line of the day goes on"

    desk.eyes.somebody = "away"
    desk.parts.glances._times.clear()
    await desk.passes(20 * MINUTE)
    assert desk.eyes.uses == ["glance"] * 3, "nobody looks at an empty chair twice"

    await desk.opens("camera")
    assert "three times" in desk.camera.text
    await desk.daemon.home.maintenance.erase(("all",))
    await desk.is_told()
    assert desk.camera.text == "It hasn’t looked today."


async def test_no_light_comes_on_for_an_answer_that_changes_nothing(desk: Desk) -> None:
    """Nobody can tell what they are with there, so nothing depends on whether they still are."""

    desk.played.front = SAFARI
    await desk.chooses(look_if_there=True)
    await desk.passes(12 * MINUTE)
    desk.touched = None
    await desk.passes(10 * MINUTE)
    assert desk.eyes.uses == []


async def test_the_page_says_what_macos_says_of_the_camera(desk: Desk) -> None:
    desk.eyes.allowed = "refused"
    await desk.opens("camera")
    await desk.parts.glances.look_up()
    await desk.is_told()
    assert desk.camera.look.allow == "Open System Settings"
