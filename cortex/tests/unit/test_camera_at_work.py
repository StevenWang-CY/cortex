"""The camera while somebody works, with the whole daemon around it. The camera itself is a stand-in
that says what a test has it see."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from cortex.libs.schemas.views import QuestionView
from cortex.services.camera import Lids, Outline, Seen, Value
from cortex.services.keeping.record import Record
from cortex.services.presentation.words import LOOKED_ON
from cortex.services.watching import Learning
from cortex.storage.key_value_store import ASKED, LEARNED, SQLiteKeyValueStore
from cortex.storage.maintenance import _OWNED
from cortex.storage.seen_store import SeenStore
from cortex.storage.whole_copy import WHAT
from cortex.tests.support.programs import until
from cortex.tests.support.socket import settled
from cortex.tests.unit.test_focus_and_strain import SAFARI, TWO, Desk

SCREEN, PHONE = (0.02, 0.6), (0.05, 1.1)
OUTLINE: Outline = tuple((k, 2 * k) for k in range(76))


class Watched(Desk):
    """Somebody whom the camera sees while it is open, every five seconds."""

    way: tuple[float, float] | None = SCREEN
    there: float | None = 1.0
    pulse: float | None = None
    closed = 0.1
    """Seconds out of five for which their eyes are."""
    uses_hands = True

    async def works(self, minutes: float) -> None:
        self.editor.comes_to_the_front()
        await self.is_heard()
        await self.goes_on(minutes)
        await self.is_told()

    async def goes_on(self, minutes: float) -> None:
        for _ in range(round(minutes * 6)):
            for seconds in (5, 5):
                self.played.wait(seconds)
                if self.uses_hands:
                    self.played.was_left(1.0)
                if self.eyes.is_open:
                    self._sees()
            self.parts.day.look()
            await self.parts.suggestions.look()
            await settled()

    def _sees(self) -> None:
        way = self.way if self.there else None
        pulse = None if self.pulse is None or not self.there else Value(self.pulse, 0.95)
        lids = None if way is None else Lids(5.0, self.closed)
        now = self.clock.continuous_ns() / 1e9
        self.eyes.sees(
            Seen(now, 5.0, self.there, way=way, lids=lids, open_eye=0.14, pulse=pulse, heard=pulse)
        )


@pytest.fixture
async def desk(tmp_path: Path) -> AsyncIterator[Watched]:
    desk = Watched(tmp_path)
    desk.eyes.now = lambda: desk.clock.continuous_ns() / 1e9
    await desk.begins(desk.editor)
    yield desk
    await desk.ends()


async def test_nobody_is_watched_who_has_not_switched_it_on(desk: Watched) -> None:
    await desk.works(20)
    await desk.opens("camera")
    assert desk.eyes.uses == []
    assert (desk.camera.title, desk.camera.open) == ("The camera is closed.", False)
    assert desk.camera.text == "It opens only when you ask for it."


async def test_it_opens_and_the_page_says_what_it_sees(desk: Watched) -> None:
    await desk.chooses(look_at_work=True)
    await desk.works(8)
    await desk.opens("camera")
    assert desk.eyes.uses == ["work"] and desk.eyes.is_open
    assert (desk.camera.title, desk.camera.open) == ("The camera is open.", True)
    assert [(row.name, row.said) for row in desk.camera.seen] == [
        ("You", "here"), ("Pulse", "—"), ("Breathing", "—"),
    ]
    desk.pulse = 71.6
    await desk.goes_on(14)
    await desk.is_told()
    assert [row.said for row in desk.camera.seen[:2]] == ["looking at the screen", "72 a minute"]


async def test_whoever_reads_with_still_hands_is_there_and_stays_with_it(desk: Watched) -> None:
    await desk.chooses(look_at_work=True)
    await desk.works(12)
    desk.uses_hands = False
    await desk.goes_on(40)
    now = desk.parts.following.estimate.now()
    assert now.deep and now.piece is not None and now.piece.seconds > 51 * 60
    [stay] = desk.parts.today.stays()
    assert desk.clock.unix_ms() - stay.end < 20_000


async def test_whoever_looks_at_their_phone_is_with_something_else(desk: Watched) -> None:
    await desk.chooses(look_at_work=True)
    await desk.works(22)
    desk.uses_hands, desk.way = False, PHONE
    await desk.goes_on(0.2)
    assert desk.parts.following.estimate.now().undivided == 1.0  # a glance is nothing
    await desk.goes_on(1.8)
    now = desk.parts.following.estimate.now()
    assert now.undivided is not None and now.undivided < 0.5 and not now.deep
    await desk.opens("camera")
    assert desk.camera.seen[0].said == "looking elsewhere"
    desk.uses_hands, desk.way = True, SCREEN
    await desk.goes_on(6)
    assert desk.parts.following.estimate.now().undivided == 1.0


async def test_an_empty_chair_is_known_within_a_minute_and_the_light_goes_out(desk: Watched) -> None:
    await desk.chooses(look_at_work=True)
    await desk.works(12)
    left = desk.clock.unix_ms()
    desk.uses_hands, desk.there = False, 0.0
    await desk.goes_on(2)
    assert not desk.eyes.is_open
    assert desk.parts.following.estimate.now().unknown == "nobody there"
    [stay] = desk.parts.today.stays()
    assert abs(stay.end - left) < 20_000  # and not five minutes later
    await desk.goes_on(30)
    assert desk.eyes.uses == ["work"]
    desk.uses_hands, desk.there = True, 1.0
    await desk.goes_on(0.5)
    assert desk.eyes.uses == ["work", "work"] and desk.eyes.is_open


@pytest.mark.parametrize("press", [
    {"kind": "pause"}, {"kind": "pause", "minutes": 30}, {"kind": "day"},
])
async def test_a_pause_closes_it_at_once(desk: Watched, press: dict[str, object]) -> None:
    await desk.chooses(look_at_work=True)
    await desk.works(3)
    await desk.opens("camera")
    desk.window.say("PAUSE_ACT", **press)
    await until(lambda: not desk.eyes.is_open)
    await until(lambda: desk.camera.text == "Cortex is paused.")
    assert not desk.camera.open and not desk.camera.seen
    await desk.goes_on(5)
    assert desk.eyes.uses == ["work"]
    desk.window.say("PAUSE_ACT", kind="resume")
    await until(lambda: not desk.parts.quiet.paused)
    await desk.goes_on(0.5)
    assert desk.eyes.is_open


async def test_whoever_switches_it_or_the_estimate_off_has_closed_it(desk: Watched) -> None:
    await desk.chooses(look_at_work=True)
    await desk.works(3)
    assert desk.eyes.is_open
    await desk.chooses(look_at_work=False)
    await until(lambda: not desk.eyes.is_open)
    await desk.chooses(look_at_work=True)
    await desk.goes_on(0.5)
    assert desk.eyes.is_open
    await desk.chooses(keyboard_and_mouse=False)
    await until(lambda: not desk.eyes.is_open)
    await desk.goes_on(5)
    assert desk.eyes.uses == ["work", "work"]


async def test_what_their_open_eye_is_like_is_told_to_the_next_use(desk: Watched) -> None:
    desk.eyes.battery = True
    await desk.chooses(look_at_work=True)
    await desk.works(3)
    assert desk.eyes.open_eye is None
    await desk.works(5)
    assert len(desk.eyes.uses) == 2 and desk.eyes.open_eye == 0.14
    await desk.chooses(camera="another")
    await desk.works(5)
    assert desk.eyes.open_eye is None, "that is only so before the same camera"


async def test_whoever_is_with_their_phone_for_long_has_a_break_as_without_a_camera(desk: Watched) -> None:
    """The line of the day ends where they last looked at this Mac, and the light goes out. And nobody
    says of them that they work beside the same error."""

    await desk.chooses(look_at_work=True)
    await desk.works(25)
    desk.editor.finds("'str' object is not callable", 88, source="Pyright")
    await desk.goes_on(2)
    left = desk.clock.unix_ms()
    desk.uses_hands, desk.way = False, PHONE
    await desk.goes_on(4)
    assert desk.eyes.is_open and len(desk.parts.today.stays()) == 1
    await desk.goes_on(20)
    assert not desk.eyes.is_open
    [stay] = desk.parts.today.stays()
    assert abs(stay.end - left) < 30_000
    assert desk.parts.following.estimate.day(0, 1 << 60).hard == ()
    assert desk.window.views == [], "nothing was suggested"
    desk.uses_hands, desk.way = True, SCREEN
    await desk.goes_on(3)
    assert desk.eyes.is_open and len(desk.parts.today.stays()) == 2


@pytest.mark.parametrize("front", ["com.apple.TV", "io.mpv", SAFARI])
async def test_beside_a_film_there_is_no_light_no_question_and_no_word_of_a_break(
    desk: Watched, front: str
) -> None:
    """Safari does not say what is in it, and of most players nobody here has heard."""

    await desk.chooses(look_at_work=True, ask_how_it_was=True)
    await desk.works(25)
    before = desk.played.front
    desk.played.front, desk.played.plays = front, True
    await desk.goes_on(0.5)
    desk.uses_hands = False
    await desk.goes_on(0.3)
    assert not desk.eyes.is_open and desk.parts.watching.stands().closed == "film"
    opened = len(desk.eyes.uses)
    await desk.goes_on(100)
    assert len(desk.eyes.uses) == opened
    assert not [view for view in desk.window.told("QUESTION_VIEW") if view["id"]]
    assert desk.window.views == []

    desk.played.front, desk.played.plays, desk.uses_hands = before, False, True
    await desk.works(16)
    desk.uses_hands = False
    await desk.goes_on(1)
    assert not [view for view in desk.window.told("QUESTION_VIEW") if view["id"]], "it was a film mostly"
    desk.uses_hands = True
    await desk.goes_on(6)
    desk.uses_hands = False
    await desk.goes_on(1)
    assert desk.window.told("QUESTION_VIEW")[-1]["id"], "and now it was work"


async def test_nobody_is_asked_how_the_last_half_hour_was_if_it_was_a_film(desk: Watched) -> None:
    """Whoever watches it is there, so for the line of the day it is no hole."""

    await desk.chooses(ask_how_it_was=True)
    await desk.works(31)
    before = desk.played.front
    desk.played.front, desk.played.plays, desk.uses_hands = SAFARI, True, False
    await desk.goes_on(25)
    desk.played.front, desk.played.plays = before, False
    await desk.goes_on(3)
    assert len(desk.parts.today.stays()) == 1
    assert not [view for view in desk.window.told("QUESTION_VIEW") if view["id"]]


async def test_beside_a_lecture_that_a_browser_tells_of_it_stays_open(desk: Watched) -> None:
    await desk.chooses(look_at_work=True, ask_how_it_was=True)
    await desk.works(25)
    desk.played.plays = True
    desk.uses_hands = False
    await desk.goes_on(20)
    assert desk.eyes.is_open, "that is work, and they look at it"
    assert not [view for view in desk.window.told("QUESTION_VIEW") if view["id"]], "but no pause in it"


async def test_it_takes_the_place_of_the_glances(desk: Watched) -> None:
    await desk.chooses(look_at_work=True, look_if_there=True)
    await desk.works(12)
    desk.uses_hands = False
    await desk.goes_on(20)
    assert desk.eyes.uses == ["work"]


async def test_the_points_of_a_face_go_to_the_page_while_it_is_seen_and_nobody_else_looks_on(
    desk: Watched,
) -> None:
    await desk.chooses(look_at_work=True)
    await desk.works(1)
    desk.eyes.draws(OUTLINE)
    await settled()
    assert desk.window.told("FACE") == []
    await desk.opens("camera")
    desk.eyes.draws(OUTLINE)
    [face] = [await desk.window.hears("FACE", 1)]
    assert face == {"points": [list(point) for point in OUTLINE]}
    assert desk.editor.told("FACE") == []

    desk.played.mirrored = True
    await desk.is_told()
    assert (desk.camera.title, desk.camera.text) == LOOKED_ON and not desk.camera.open
    desk.eyes.draws(OUTLINE)
    desk.played.mirrored = False
    await desk.is_told()
    desk.window.say("PAGE_WATCH", page="camera", on=False)
    await until(lambda: desk.parts.watching.show is None)
    desk.eyes.draws(OUTLINE)
    await settled()
    assert len(desk.window.told("FACE")) == 1


async def test_nothing_of_it_is_in_the_log(desk: Watched, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("DEBUG")
    desk.pulse = 71.6
    await desk.chooses(look_at_work=True)
    await desk.works(22)
    desk.uses_hands, desk.way = False, PHONE
    await desk.goes_on(3)
    assert desk.parts.sight.now().looks_away
    said = " ".join(record.getMessage() for record in caplog.records)
    assert not any(word in said for word in ("71.6", "72", "0.02", "1.1", "phone", "elsewhere"))


# -- what is kept of it ---------------------------------------------------------------


async def test_every_five_minutes_are_a_row_that_outlives_a_restart(desk: Watched) -> None:
    await desk.chooses(look_at_work=True)
    desk.pulse = 71.6
    await desk.works(27)
    desk.uses_hands, desk.way = False, PHONE
    await desk.goes_on(4)
    desk.there = 0.0
    await desk.goes_on(4)
    rows = desk.parts.sight.between(0, 1 << 60)
    assert [row.there for row in rows] == [100] * 6 + [pytest.approx(40, abs=25)]
    assert rows[1].at_screen is None, "nobody knows yet where the screens are"
    assert [row.at_screen for row in rows[4:]] == [100, pytest.approx(40, abs=20), 0]
    assert all(abs((row.pulse or 0) - 716) <= 10 for row in rows)
    assert {row.eyes_closed for row in rows[:5]} == {20} and rows[-1].eyes_closed is None
    assert max(row.looked for row in rows) == 300

    await desk.parts.write_down()
    again = SeenStore(desk.daemon.home.database)
    await again.load()
    assert again.between(0, 1 << 60) == desk.parts.sight.between(0, 1 << 60)


async def test_five_minutes_in_which_cortex_was_started_again_keep_what_there_was(tmp_path: Path) -> None:
    desk = Watched(tmp_path)
    desk.eyes.now = lambda: desk.clock.continuous_ns() / 1e9
    desk.pulse = 71.6
    await desk.begins(desk.editor)
    await desk.chooses(look_at_work=True)
    await desk.works(14.5)
    await desk.parts.write_down()
    before = desk.parts.sight.between(0, 1 << 60)
    assert before[2].looked > 250 and before[2].pulse is not None
    await desk.ends()
    again = Watched(tmp_path, desk.clock)
    again.eyes.now = lambda: again.clock.continuous_ns() / 1e9
    await again.begins(again.editor)
    await again.works(6)
    after = again.parts.sight.between(0, 1 << 60)
    assert after[:3] == before and len(after) == 4
    await again.ends()


async def test_whoever_erases_a_day_of_last_week_has_lost_nothing_of_today(desk: Watched) -> None:
    await desk.chooses(look_at_work=True, ask_how_it_was=True)
    desk.pulse = 71.6
    await desk.works(30)
    desk.uses_hands = False
    await desk.goes_on(0.4)
    assert desk.window.told("QUESTION_VIEW")[-1]["id"]
    desk.uses_hands = True
    await desk.goes_on(4)
    asked, knows = desk.parts.question._asked, desk.parts.sight.now()
    assert knows.looks_away is False
    day = 86_400_000
    await desk.daemon.home.maintenance.erase_between(TWO - 7 * day, TWO - 6 * day)
    assert desk.parts.sight.now() == knows
    await desk.goes_on(3)
    rows = desk.parts.sight.between(0, 1 << 60)
    assert [row.looked for row in rows[1:7]] == [300] * 6
    kept = await SQLiteKeyValueStore(desk.daemon.home.database, clock=desk.clock).get_json(ASKED)
    assert kept is not None and [one[0] for one in kept["asked"]] == [one.at for one in asked]


async def test_whatever_was_learned_has_an_owner_who_erases_one_day_of_it(desk: Watched) -> None:
    """Else all of it goes with any day. Every record is named in one place."""

    learned = {
        owner._record._key for owner in vars(desk.parts).values()
        if isinstance(getattr(owner, "_record", None), Record)
        and getattr(owner._record._store, "_namespace", "") == LEARNED
    }  # fmt: skip
    assert {ASKED, "breaks", "onward"} <= learned <= set(_OWNED)


@pytest.mark.parametrize("what", ["this day", "what it knows", "everything"])
async def test_what_the_camera_saw_goes_with_the_rest(desk: Watched, what: str) -> None:
    await desk.chooses(look_at_work=True)
    await desk.works(12)
    assert desk.parts.sight.between(0, 1 << 60)
    if what == "this day":
        await desk.daemon.home.maintenance.erase_between(TWO - 1, TWO + 1_000_000_000)
    elif what == "what it knows":
        desk.window.say("FORGET_FOCUS")
        await desk.window.hears("FORGET_FOCUS", 1)
    else:
        await desk.daemon.home.maintenance.erase(("all",))
    assert desk.parts.sight.between(0, 1 << 60) == []
    left = await desk.daemon.home.database.read(
        lambda connection: connection.execute("SELECT COUNT(*) FROM estimate_seen").fetchone()[0]
    )
    assert left == 0


async def test_a_copy_of_everything_has_it_in_words(desk: Watched) -> None:
    await desk.chooses(look_at_work=True)
    await desk.works(12)
    await desk.parts.sight._rows.written()
    whole = json.loads((await desk.daemon.home.copy.make()).read_text(encoding="utf-8"))
    table = whole["database"]["estimate_seen"]
    assert "What the camera saw of you" in str(table) and str(table).count("start_unix_ms") == 2
    in_words = {
        "start_unix_ms": "each five minutes", "looked_seconds": "how much of them", "there": "you were there",
        "at_screen": "looked at a screen", "pulse": "your pulse", "breathing": "your breaths a minute",
        "eyes_closed": "your eyes were closed",
    }  # fmt: skip
    columns = await desk.daemon.home.database.read(
        lambda connection: [row[1] for row in connection.execute("PRAGMA table_info(estimate_seen)")]
    )
    assert list(in_words) == columns, "whoever changes them looks at the words as well"
    left = WHAT["estimate_seen"]
    for words in in_words.values():
        assert words in left, words
        left = left.replace(words, "")
    assert " how " not in left and " your " not in left, "nothing is spoken of that is not there"


# -- how it was, in their own word --------------------------------------------------------


async def test_they_are_asked_and_what_they_say_is_what_holds(desk: Watched) -> None:
    await desk.chooses(ask_how_it_was=True)
    await desk.works(30)
    assert desk.window.told("QUESTION_VIEW") == [], "their hands are at work"
    desk.uses_hands = False
    await desk.goes_on(0.4)
    asked = QuestionView.model_validate(desk.window.told("QUESTION_VIEW")[-1])
    assert asked.title == "How was the last half hour?" and desk.editor.told("QUESTION_VIEW") == []
    desk.window.say("SAID_ACT", word="hard", start=asked.start, end=asked.end)
    await until(lambda: desk.window.told("QUESTION_VIEW")[-1]["id"] == "")
    assert desk.parts.following.going().hard
    [word] = desk.parts.following.estimate._rows.said(0, 1 << 60)
    assert word[:3] == (asked.start, asked.end, "hard")
    assert desk.parts.question._asked[-1].answered


@pytest.mark.parametrize(("word", "after"), [(None, 51), ("easy", 75), ("usual", 75)])
async def test_what_they_say_themselves_goes_before_any_guess(
    desk: Watched, monkeypatch: pytest.MonkeyPatch, word: str | None, after: int
) -> None:
    """It looks hard all the while, so a break comes sooner. But whoever says that it was not is
    believed for half an hour."""

    monkeypatch.setattr(Learning, "hard_since", property(lambda self: 1))
    await desk.works(44)
    if word is not None:
        await desk.says(word)
    minutes = 44
    while not desk.window.cards and minutes < 95:
        await desk.goes_on(0.7)
        desk.uses_hands = False
        await desk.goes_on(0.3)
        desk.uses_hands = True
        minutes += 1
    assert "without a break" in desk.window.cards[0].title
    assert minutes == pytest.approx(after, abs=2)


async def test_as_usual_is_kept_like_the_two_others(desk: Watched) -> None:
    await desk.works(30)
    await desk.says("usual")
    await desk.parts.following.estimate.written()
    rows = await desk.daemon.home.database.read(
        lambda connection: [row[0] for row in connection.execute("SELECT answer FROM estimate_said")]
    )
    assert rows == ["usual"]
    assert not desk.parts.today.view().table.underlined


@pytest.mark.parametrize("what", ["a pause", "somebody looks on"])
async def test_nobody_is_asked_who_has_pressed_pause_just_then(desk: Watched, what: str) -> None:
    """The disk may take a moment to write down that they were asked. Afterwards they are asked as if
    nothing had been."""

    await desk.chooses(ask_how_it_was=True)
    await desk.works(30)
    desk.uses_hands = False
    record = desk.parts.question._record
    write, begun, go_on = record.write, asyncio.Event(), asyncio.Event()

    async def slowly() -> bool:
        begun.set()
        await go_on.wait()
        return await write()

    record.write = slowly  # type: ignore[method-assign]
    going = asyncio.create_task(desk.goes_on(0.4))
    await begun.wait()
    record.write = write  # type: ignore[method-assign]
    if what == "a pause":
        desk.window.say("PAUSE_ACT", kind="pause")
        await until(lambda: desk.parts.quiet.paused)
    else:
        desk.played.mirrored = True
    go_on.set()
    await going
    assert not [view for view in desk.window.told("QUESTION_VIEW") if view["id"]]
    assert desk.parts.question._asked == []
    if what == "a pause":
        desk.window.say("PAUSE_ACT", kind="resume")
        await until(lambda: not desk.parts.quiet.paused)
    desk.played.mirrored = False
    await desk.goes_on(0.4)
    assert desk.window.told("QUESTION_VIEW")[-1]["id"]


async def test_a_question_goes_with_a_pause(desk: Watched) -> None:
    await desk.chooses(ask_how_it_was=True)
    await desk.works(30)
    desk.uses_hands = False
    await desk.goes_on(0.4)
    assert desk.window.told("QUESTION_VIEW")[-1]["id"]
    desk.window.say("PAUSE_ACT", kind="pause")
    await until(lambda: desk.window.told("QUESTION_VIEW")[-1]["id"] == "")


async def test_diagnostics_says_that_it_was_open_and_for_how_long(desk: Watched) -> None:
    await desk.chooses(look_at_work=True)
    await desk.works(30)
    await desk.chooses(look_at_work=False)
    await until(lambda: not desk.eyes.is_open)
    await settled()
    noted = [one.text for one in desk.parts.diagnostics.now().happened if "camera" in one.text]
    assert noted == [
        "The camera was open for thirty minutes while you worked.",
        "The camera is open while you work.",
    ]
