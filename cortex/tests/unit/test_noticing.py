"""What Cortex finds worth saying, when, and what the card then says.

Every scene is told in looks, one every ten seconds, as the daemon takes them.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC

import pytest

from cortex.libs.schemas.context import (
    BrowserContext,
    Diagnostic,
    EditorContext,
    TabInfo,
    TaskContext,
)
from cortex.libs.schemas.leetcode import LeetCodeContext, SubmissionResult
from cortex.services.noticing import (
    Going,
    HardGoing,
    Look,
    Noticed,
    Noticing,
    Question,
    as_plan,
    look_at,
)
from cortex.services.noticing.look import Fault, File, Page
from cortex.services.noticing.pages import page_about_error, page_about_topic, search_for
from cortex.services.noticing.rules import AWAY
from cortex.services.presentation.words import Calendar

TICK = 10.0
MINUTE = 60.0

WRONG = Fault("Type 'string' is not assignable to type 'number'.", 88, "ts", "2322")
PARSER = File("/work/shop/parser.ts", 70, 110)
SPEC = Page(3, "aaaa000000000003", "RFC 9110: HTTP Semantics", "https://www.rfc-editor.org", "documentation")
VIDEO = Page(9, "aaaa000000000009", "Ten hours of rain", "https://www.youtube.com", "video")
NEWS = Page(8, "aaaa000000000008", "Front page", "https://www.reddit.com", "social")


def on_the_wall(at: float) -> str:
    """The clock of the looks begins at midnight."""

    return Calendar(UTC).clock(round(at * 1000))


class Desk:
    """Somebody at a Mac, seen every ten seconds."""

    def __init__(self) -> None:
        self.off: set[str] = set()
        self.said: set[tuple[str, str]] = set()
        self.noticing = Noticing(
            off=lambda: self.off, may_say=lambda one: (one.rule, one.about) not in self.said
        )
        self.now = 1_000.0
        half_an_hour = Going(worked=30 * MINUTE)
        self.look = Look(
            at=self.now, working=True, present=True, going=half_an_hour, time=on_the_wall
        )

    def sees(self, seconds: float, **change: object) -> Noticed | None:
        """Let this much time pass with these things in front. The last word counts."""

        self.look = replace(self.look, **change)  # type: ignore[arg-type]
        noticed = None
        for _ in range(max(1, round(seconds / TICK))):
            self.now += TICK
            noticed = self.noticing.look(replace(self.look, at=self.now))
        return noticed

    def waits_for(self, seconds: float, **change: object) -> tuple[float, Noticed] | None:
        """How long it took until something was said, if it was."""

        begun = self.now
        self.look = replace(self.look, **change)  # type: ignore[arg-type]
        while self.now - begun < seconds:
            self.now += TICK
            noticed = self.noticing.look(replace(self.look, at=self.now))
            if noticed:
                return self.now - begun, noticed
        return None

    def says(self, noticed: Noticed) -> None:
        self.said.add((noticed.rule, noticed.about))


def at_work(file: File = PARSER) -> Desk:
    desk = Desk()
    assert desk.sees(MINUTE, front="editor", file=file) is None
    return desk


def with_faults(*faults: Fault, file: File = PARSER) -> File:
    return replace(file, faults=faults)


# -- the same error ---------------------------------------------------------


def test_an_error_that_stays_in_sight_for_eight_minutes_of_work() -> None:
    desk = at_work()
    waited, noticed = desk.waits_for(20 * MINUTE, file=with_faults(WRONG)) or (0, None)
    assert noticed is not None
    assert waited == pytest.approx(8 * MINUTE, abs=TICK)
    assert noticed.headline == "The same error for eight minutes."
    assert noticed.summary == "parser.ts, line 88: Type 'string' is not assignable to type 'number'."
    assert noticed.step.action_type == "search_error"
    assert noticed.step.target == "TypeScript error TS2322"
    assert noticed.reasons == ("The error came up at 0:17 in parser.ts, and has been there since.",)
    assert noticed.why_step == "Cortex knows no page about it, so it offers a search."


def test_an_error_with_a_page_of_its_own_opens_that_page() -> None:
    desk = at_work()
    moved = Fault("borrow of moved value: `order`", 90, "rustc", "E0382")
    noticed = desk.sees(9 * MINUTE, file=with_faults(moved))
    assert noticed is not None
    assert noticed.step.action_type == "open_url"
    assert noticed.step.target == "https://doc.rust-lang.org/error_codes/E0382.html"
    assert noticed.step.label == "E0382 in the Rust error index"
    assert noticed.why_step == "The Rust error index has a page about E0382."
    rule = Fault("'x' is assigned a value but never used.", 90, "eslint", "no-unused-vars")
    noticed = at_work().sees(9 * MINUTE, file=with_faults(rule))
    assert noticed is not None
    assert noticed.why_step == "The ESLint rules have a page about no-unused-vars."


def test_what_was_there_when_the_file_was_opened_may_well_be_known() -> None:
    desk = Desk()
    assert desk.waits_for(60 * MINUTE, front="editor", file=with_faults(WRONG)) is None


def test_an_error_out_of_sight_is_not_what_they_are_working_on() -> None:
    desk = at_work()
    far = replace(WRONG, line=600)
    assert desk.waits_for(60 * MINUTE, file=with_faults(far)) is None


def test_time_away_from_the_keyboard_does_not_count() -> None:
    desk = at_work()
    assert desk.waits_for(60 * MINUTE, file=with_faults(WRONG), working=False) is None
    waited, _ = desk.waits_for(20 * MINUTE, working=True) or (0, None)
    assert waited == pytest.approx(8 * MINUTE, abs=TICK)


def test_what_happened_while_nobody_looked_does_not_count() -> None:
    desk = at_work()
    desk.sees(4 * MINUTE, file=with_faults(WRONG))
    desk.now += 20 * MINUTE
    waited, noticed = desk.waits_for(20 * MINUTE) or (0, None)
    assert waited == pytest.approx(4 * MINUTE, abs=2 * TICK)
    assert noticed is not None and noticed.reasons == (
        "The error came up at 0:17 in parser.ts, and has been there since.",
        "You have worked with it in sight for eight minutes of that time.",
    )


def test_errors_that_come_and_go_while_a_line_is_written_say_nothing() -> None:
    desk = at_work()
    for line in range(80, 180):
        passing = Fault(f"Expected '{line}'", 88, "ts", f"1{line}")
        assert desk.sees(20, file=with_faults(passing)) is None


def test_five_errors_that_differ_in_a_name_are_five_errors() -> None:
    """Whoever writes new code from the top down has one after the other, each for a minute or two.
    Nobody is told that this was one error, that it stayed, or that it came back."""

    desk = at_work()
    for line, name in enumerate(("cart", "total", "discount", "customer", "address"), 86):
        fault = Fault(f"Cannot find name '{name}'.", line, "ts", "2304")
        assert desk.sees(2 * MINUTE, file=with_faults(fault)) is None
        assert desk.sees(1.5 * MINUTE, file=PARSER) is None
        assert desk.noticing.hard == ()
    waited, noticed = desk.waits_for(20 * MINUTE, file=with_faults(fault)) or (0, None)
    assert waited == pytest.approx(6 * MINUTE, abs=2 * TICK)
    assert noticed is not None
    assert noticed.reasons[0] == "The error came up at 0:31 in parser.ts, went once, and is back."


def test_what_differs_only_in_a_name_is_not_said_a_second_time() -> None:
    desk = at_work()
    for name in ("cart", "total"):
        fault = Fault(f"Cannot find name '{name}'.", 88, "ts", "2304")
        noticed = desk.sees(9 * MINUTE, file=with_faults(fault))
        assert (noticed is not None) is (name == "cart")
        if noticed is not None:
            desk.says(noticed)


def test_an_error_that_came_back_is_told_so() -> None:
    desk = at_work()
    for _ in range(2):
        assert desk.sees(2 * MINUTE, file=with_faults(WRONG)) is None
        assert desk.sees(3 * MINUTE, file=PARSER) is None
    waited, noticed = desk.waits_for(20 * MINUTE, file=with_faults(WRONG)) or (0, None)
    assert waited == pytest.approx(4 * MINUTE, abs=4 * TICK), "four of the eight were before"
    assert noticed is not None
    assert noticed.reasons[0] == "The error came up at 0:17 in parser.ts, went twice, and is back."


def test_an_error_was_not_gone_because_they_looked_at_another_file() -> None:
    desk, other = at_work(), File("/work/shop/cart.ts", 1, 40)
    desk.sees(5 * MINUTE, file=with_faults(WRONG))
    desk.sees(4 * MINUTE, file=other)
    noticed = desk.sees(4 * MINUTE, file=with_faults(WRONG))
    assert noticed is not None and not any("is back" in reason for reason in noticed.reasons)


def test_a_flicker_between_two_looks_is_no_coming_back() -> None:
    desk = at_work()
    for _ in range(18):
        desk.sees(40, file=with_faults(WRONG))
        noticed = desk.sees(TICK, file=PARSER)
    noticed = desk.sees(MINUTE, file=with_faults(WRONG))
    assert noticed is not None
    assert not any("back" in reason for reason in noticed.reasons)


def test_a_file_full_of_errors_is_broken_in_some_other_way() -> None:
    desk = at_work()
    many = tuple(replace(WRONG, line=80 + place, code=str(2300 + place)) for place in range(6))
    assert desk.waits_for(30 * MINUTE, file=with_faults(*many)) is None


def test_looking_it_up_in_between_does_not_start_it_over() -> None:
    desk = at_work()
    desk.sees(5 * MINUTE, file=with_faults(WRONG))
    assert desk.sees(4 * MINUTE, front="browser", page=SPEC, pages=(SPEC,)) is None
    waited, _ = desk.waits_for(20 * MINUTE, front="editor") or (0, None)
    assert waited == pytest.approx(3 * MINUTE, abs=2 * TICK)


@pytest.mark.parametrize(("going", "minutes", "sooner"), [
    (Going(hard=True), 5, True), (Going(hard=True, deep=True), 5, True), (Going(deep=True), 20, False),
], ids=["said so", "said so and deep", "long with one thing"])
def test_how_it_goes_for_them_only_moves_the_moment(going: Going, minutes: int, sooner: bool) -> None:
    desk = at_work()
    waited, noticed = desk.waits_for(30 * MINUTE, file=with_faults(WRONG), going=going) or (0, None)
    assert noticed is not None
    assert waited == pytest.approx(minutes * MINUTE, abs=TICK)
    said = ("Sooner than usual, because you said that it is hard going.",)
    assert noticed.why_now == said * sooner
    assert "ooner" not in as_plan(noticed).causal_explanation, "Claude is told of no such thing"
    # Without an error there is nothing to say, however it goes.
    assert at_work().waits_for(60 * MINUTE, going=going) is None


def test_a_card_says_why_cortex_speaks_and_why_its_step_can_help() -> None:
    """In this order. If the step is somebody else's, the last of it goes."""

    _, noticed = at_work().waits_for(30 * MINUTE, file=with_faults(WRONG)) or (0, None)
    assert noticed is not None and noticed.reasons and noticed.why_step
    assert as_plan(noticed).causal_explanation == " ".join((*noticed.reasons, noticed.why_step))


@pytest.mark.parametrize(("failed", "minutes"), [(-1, 20), (3, 8), (12, 12)])
def test_whoever_runs_into_it_does_not_write_past_it(failed: float, minutes: float) -> None:
    """Whoever has been in one repository for ten minutes is with one thing, also if they are stuck.
    A test that fails after the error has appeared tells the two apart."""

    desk = at_work()
    at = desk.now + failed * MINUTE
    broken = with_faults(WRONG)
    waited, noticed = 0.0, None
    while noticed is None and waited < 30 * MINUTE:
        known = at if desk.now + TICK >= at else None
        noticed = desk.sees(TICK, file=broken, going=Going(deep=True, failed=known))
        waited += TICK
    assert noticed is not None and noticed.why_now == ()
    assert waited == pytest.approx(minutes * MINUTE, abs=2 * TICK)


def test_a_word_that_was_taken_back_does_not_hurry_anybody() -> None:
    desk = at_work()
    desk.sees(4 * MINUTE, file=with_faults(WRONG), going=Going(hard=True))
    waited, _ = desk.waits_for(20 * MINUTE, going=Going()) or (0, None)
    assert waited == pytest.approx(4 * MINUTE, abs=2 * TICK)


def test_what_is_hard_going_is_known_whether_or_not_there_is_a_step_for_it() -> None:
    desk = at_work()
    begun = desk.now
    wordless = with_faults(Fault("", 88))
    assert desk.sees(7 * MINUTE, file=wordless) is None and desk.noticing.hard == ()
    assert desk.sees(5 * MINUTE) is None
    (hard,) = desk.noticing.hard
    assert hard.minutes == 11 and hard.since == pytest.approx(begun, abs=TICK)
    desk.sees(TICK, file=PARSER)
    assert desk.noticing.hard == (), "it is gone"


def test_an_error_without_words_cannot_be_looked_up() -> None:
    desk = at_work()
    assert desk.waits_for(20 * MINUTE, file=with_faults(Fault("", 88))) is None


# -- a hard problem ---------------------------------------------------------


def attempt(wrong: int, **more: object) -> LeetCodeContext:
    given: dict[str, object] = {
        "problem_id": "koko-eating-bananas", "title": "Koko Eating Bananas",
        "tags": ["Array", "Binary Search"], "wrong_answer_count": wrong,
        "last_submission_result": SubmissionResult.WRONG_ANSWER if wrong else None,
    }
    return LeetCodeContext.model_validate(given | more)


def test_the_third_failed_attempt_brings_a_page_about_the_method() -> None:
    desk = Desk()
    assert desk.sees(MINUTE, front="browser", attempt=attempt(2)) is None
    noticed = desk.sees(TICK, attempt=attempt(3))
    assert noticed is not None
    assert noticed.headline == "Three failed attempts at Koko Eating Bananas."
    assert noticed.summary == "LeetCode files it under Binary Search. This page explains the idea."
    assert noticed.step.label == "Binary search"
    assert noticed.step.target == "https://cp-algorithms.com/num_methods/binary_search.html"


def test_the_second_is_enough_after_a_long_time_or_a_word() -> None:
    desk = Desk()
    desk.sees(MINUTE, front="browser", attempt=attempt(1))
    waited, noticed = desk.waits_for(60 * MINUTE, attempt=attempt(2)) or (0, None)
    assert noticed is not None and noticed.headline.startswith("Two failed attempts")
    assert waited == pytest.approx(19 * MINUTE, abs=2 * TICK), "twenty since the first"

    told = Desk()
    told.sees(MINUTE, front="browser", attempt=attempt(1), going=Going(hard=True))
    assert told.noticing.hard == ()
    assert told.sees(TICK, attempt=attempt(2)) is not None
    assert told.noticing.hard == (HardGoing("koko-eating-bananas", 1_010.0, failed=2),)


def test_whoever_tries_another_problem_in_between_has_not_begun_anew_with_the_first() -> None:
    desk, other = Desk(), attempt(2, problem_id="two-sum", title="Two Sum")
    desk.sees(TICK, front="browser", attempt=attempt(1))
    began = desk.now
    desk.sees(12 * MINUTE, attempt=other)
    desk.sees(TICK, attempt=attempt(2))
    assert desk.noticing.hard == (HardGoing("koko-eating-bananas", began, failed=2),)
    waited, _ = desk.waits_for(20 * MINUTE) or (0, None)
    assert waited == pytest.approx(8 * MINUTE, abs=2 * TICK), "twenty since the first"

    desk.sees(TICK, attempt=None)
    desk.now += 5 * 60 * MINUTE
    desk.sees(TICK, attempt=attempt(2))
    assert desk.noticing.hard[0].since == desk.now, "a later day is another beginning"


def test_another_problem_begins_anew() -> None:
    desk = Desk()
    desk.sees(30 * MINUTE, front="browser", attempt=attempt(1))
    other = attempt(2, problem_id="two-sum", title="Two Sum")
    assert desk.waits_for(19 * MINUTE, attempt=other) is None


@pytest.mark.parametrize(
    "more",
    [{"accepted": True}, {"tags": ["Array", "Hash Table"]}, {"tags": []}, {"problem_id": None}],
    ids=["solved", "no page about it", "no topic", "no problem"],
)
def test_without_a_page_or_a_problem_there_is_nothing_to_say(more: dict[str, object]) -> None:
    assert Desk().sees(MINUTE, front="browser", attempt=attempt(5, **more)) is None


def test_a_problem_with_a_long_name_leaves_room_for_the_rest() -> None:
    title = "Find the Longest Substring of Distinct Letters Without Repeating Any"
    noticed = Desk().sees(TICK, front="browser", attempt=attempt(4, title=title))
    assert noticed is not None
    assert noticed.headline == "Four failed attempts."


# -- adrift -----------------------------------------------------------------


def set_out(goal: str = "Finish the parser") -> Desk:
    desk = Desk()
    assert desk.sees(5 * MINUTE, front="editor", file=PARSER, goal=goal, pages=(SPEC, VIDEO)) is None
    return desk


def test_ten_minutes_elsewhere_and_one_press_back() -> None:
    desk = set_out()
    waited, noticed = desk.waits_for(30 * MINUTE, front="browser", page=NEWS, working=False) or (0, None)
    assert noticed is not None
    assert waited == pytest.approx(10 * MINUTE, abs=TICK)
    assert noticed.headline == "Ten minutes on reddit.com."
    assert noticed.summary == "On now: Finish the parser"
    assert noticed.step.action_type == "resume_last_active_file"
    assert noticed.step.target == "/work/shop/parser.ts:90"
    assert noticed.step.label == "parser.ts, line 90"
    assert noticed.reasons == ("You were last at work in parser.ts at 0:21.",)
    assert noticed.question is None, "why they are there, only they know"


def test_the_title_of_a_video_proves_nothing_so_it_has_twenty() -> None:
    desk = set_out("Study for the linear algebra exam")
    lecture = replace(VIDEO, title="Eigenvectors and eigenvalues")
    desk.sees(6 * MINUTE, front="browser", page=NEWS, working=False)
    waited, _ = desk.waits_for(60 * MINUTE, page=lecture) or (0, None)
    assert waited == pytest.approx(14 * MINUTE, abs=2 * TICK)


@pytest.mark.parametrize(
    ("worked", "minutes"), [(51, 20), (49, 10), (4, 10), (2, 20), (0, 20)],
    ids=["long", "not so long", "begun again", "hardly begun", "straight from a break"],
)  # fmt: skip
def test_a_break_has_time_whether_it_begins_or_goes_on(worked: int, minutes: int) -> None:
    desk = set_out()
    away = {"front": "browser", "page": NEWS, "working": False}
    desk.sees(TICK, going=Going(worked=worked * MINUTE), **away)
    # What counts is how it was when they came there, not what the time there makes of it.
    waited, _ = desk.waits_for(60 * MINUTE, going=Going(worked=30 * MINUTE)) or (0, None)
    assert waited == pytest.approx(minutes * MINUTE, abs=2 * TICK)


@pytest.mark.parametrize(("away", "adrift"), [(29, True), (31, False)])
def test_after_half_an_hour_away_nobody_drifts_until_they_have_begun_again(
    away: int, adrift: bool
) -> None:
    desk = set_out()
    desk.now += away * MINUTE
    film = {"front": "browser", "page": VIDEO, "working": False}
    desk.sees(TICK, going=Going(worked=0.0, rested=away * MINUTE), **film)
    evening = Going(worked=40 * MINUTE, rested=away * MINUTE)
    assert (desk.waits_for(80 * MINUTE, going=evening) is not None) is adrift
    # Some minutes at work, and it holds for them like for everybody.
    desk.sees(3.5 * MINUTE, front="editor", file=PARSER, working=True)
    assert desk.waits_for(30 * MINUTE, **film) is not None


def test_whoever_has_not_begun_is_not_adrift() -> None:
    desk = Desk()
    pages = (SPEC, VIDEO, NEWS)
    desk.sees(2.5 * MINUTE, front="browser", page=SPEC, pages=pages, goal="Read about caching")
    assert desk.waits_for(60 * MINUTE, page=NEWS, working=False) is None


def test_back_to_the_page_they_worked_with_if_that_was_no_file() -> None:
    desk = Desk()
    pages = (SPEC, NEWS)
    desk.sees(5 * MINUTE, front="browser", page=SPEC, pages=pages, goal="Read about caching")
    noticed = desk.sees(11 * MINUTE, page=NEWS, working=False)
    assert noticed is not None
    assert noticed.step.action_type == "highlight_tab"
    assert noticed.step.metadata == {
        "tab_id": 3, "page": "aaaa000000000003",
        "tab_title": "RFC 9110: HTTP Semantics", "site": "https://www.rfc-editor.org",
    }
    assert noticed.reasons == ("You were last at work on that page at 0:21.",)


def test_the_way_back_leads_to_no_chat() -> None:
    desk = set_out()
    chat = Page(7, "aaaa000000000007", "general", "https://mail.google.com", "other")
    desk.sees(5 * MINUTE, front="browser", page=chat, pages=(chat, NEWS))
    noticed = desk.sees(11 * MINUTE, page=NEWS, working=False)
    assert noticed is not None and noticed.step.label == "parser.ts, line 90"


def test_a_tab_that_is_closed_is_no_way_back() -> None:
    desk = Desk()
    desk.sees(5 * MINUTE, front="browser", page=SPEC, pages=(SPEC, VIDEO), goal="Read about caching")
    assert desk.waits_for(30 * MINUTE, page=VIDEO, pages=(VIDEO,), working=False) is None


def test_without_a_goal_nobody_is_adrift() -> None:
    assert set_out(goal="").waits_for(60 * MINUTE, front="browser", page=VIDEO) is None


@pytest.mark.parametrize(
    ("goal", "title"),
    [
        ("Learn the violin concerto", "Violin concerto, second movement"),
        ("看完分布式系统课程", "看完分布式系统课程 第三讲"),
        ("Learn SQL", "SQL Tutorial - Full Database Course for Beginners"),
        ("写解析器", "编译原理第三讲：解析器怎么写"),
    ],
)
def test_a_video_about_the_goal_is_the_goal(goal: str, title: str) -> None:
    desk = set_out(goal)
    page = replace(VIDEO, title=title)
    assert desk.waits_for(60 * MINUTE, front="browser", page=page, pages=(page,)) is None


def test_nobody_is_there_so_nobody_is_adrift() -> None:
    desk = set_out()
    away = desk.waits_for(60 * MINUTE, front="browser", page=VIDEO, working=False, present=False)
    assert away is None


def test_a_look_at_a_chat_now_and_then_is_no_drifting() -> None:
    desk = set_out()
    chat = replace(VIDEO, title="general", site="https://app.slack.com", kind="social")
    for _ in range(12):
        assert desk.sees(MINUTE, front="browser", page=chat, pages=(chat,)) is None
        assert desk.sees(4 * MINUTE, front="editor") is None


def test_several_sites_are_named() -> None:
    desk = set_out()
    desk.sees(12 * MINUTE, front="browser", page=VIDEO)
    noticed = desk.sees(9 * MINUTE, page=NEWS)
    assert noticed is not None
    assert noticed.headline == "Twenty minutes on youtube.com and reddit.com."


# -- scattered --------------------------------------------------------------


def tabs(many: int) -> tuple[Page, ...]:
    return tuple(
        Page(20 + place, f"bbbb{place:012d}", f"Result {place}", "https://example.org", "other")
        for place in range(many)
    )


def test_eight_tabs_in_four_minutes_and_the_one_they_had_stayed_with() -> None:
    desk = Desk()
    others = tabs(9)
    desk.sees(7 * MINUTE, front="browser", page=SPEC, pages=(SPEC, *others))
    noticed = None
    for page in others:
        noticed = noticed or desk.sees(20, page=page)
    assert noticed is not None
    assert noticed.headline == "Eight pages in four minutes."
    assert noticed.summary == "There is one you had stayed with for six minutes."
    assert noticed.step.label == "RFC 9110: HTTP Semantics"
    assert noticed.reasons == ("You were last on it at 0:23.",)
    assert noticed.question is None


def test_the_way_back_from_many_tabs_leads_to_no_calendar() -> None:
    desk, others = Desk(), tabs(9)
    calendar = Page(4, "aaaa000000000004", "Calendar", "https://calendar.google.com", "other")
    desk.sees(20 * MINUTE, front="browser", page=calendar, pages=(SPEC, calendar, *others))
    assert all(desk.sees(20, page=page) is None for page in others)
    desk.sees(5 * MINUTE, page=SPEC)
    noticed = [desk.sees(20, page=page) for page in others][-1]
    assert noticed is not None and noticed.step.label == "RFC 9110: HTTP Semantics"


def test_the_page_of_yesterday_is_not_where_they_had_stayed() -> None:
    desk = Desk()
    others, paper = tabs(9), replace(SPEC, tab=4, digest="aaaa000000000004", title="A paper")
    pages = (SPEC, paper, *others)
    desk.sees(50 * MINUTE, front="browser", page=SPEC, pages=pages)
    desk.now += 16 * 60 * MINUTE
    desk.sees(5 * MINUTE, page=paper)
    for page in others:
        noticed = desk.sees(20, page=page)
    assert noticed is not None and noticed.step.label == "A paper"


def test_many_tabs_without_one_they_had_stayed_with() -> None:
    desk = Desk()
    others = tabs(12)
    assert all(desk.sees(20, front="browser", page=page, pages=others) is None for page in others)


def test_few_tabs_are_no_scatter() -> None:
    desk = Desk()
    others = tabs(6)
    desk.sees(7 * MINUTE, front="browser", page=SPEC, pages=(SPEC, *others))
    for _ in range(5):
        assert all(desk.sees(20, page=page) is None for page in others)


# -- all of them ------------------------------------------------------------


def test_what_may_not_be_said_now_is_said_later_if_it_is_still_true() -> None:
    desk = at_work()
    first = desk.sees(9 * MINUTE, file=with_faults(WRONG))
    later = desk.sees(5 * MINUTE)
    assert first and later and later.headline == "The same error for thirteen minutes."


def test_nothing_is_said_twice() -> None:
    desk = at_work()
    noticed = desk.sees(9 * MINUTE, file=with_faults(WRONG))
    assert noticed is not None
    desk.says(noticed)
    assert desk.waits_for(3 * 60 * MINUTE) is None


def test_a_reason_that_is_switched_off_is_not_looked_at_and_begins_anew() -> None:
    desk = at_work()
    desk.off = {"adrift", "scattered"}
    desk.sees(2 * MINUTE, goal="write the parser")
    assert desk.sees(30 * MINUTE, front="browser", page=VIDEO, pages=(VIDEO,)) is None
    desk.off = set()
    assert desk.sees(MINUTE) is None, "nobody has counted meanwhile"


def test_what_is_hard_going_is_known_whether_or_not_it_may_be_said() -> None:
    desk = at_work()
    desk.off = {"same error"}
    assert desk.waits_for(20 * MINUTE, file=with_faults(WRONG)) is None
    (hard,) = desk.noticing.hard
    assert hard.minutes == 19
    desk.off = set()
    noticed = desk.sees(TICK)
    assert noticed is not None and noticed.headline == "The same error for twenty minutes."


def test_after_one_thing_was_said_another_can_be() -> None:
    desk = at_work()
    other = Fault("Property 'x' does not exist on type 'Y'.", 91, "ts", "2339")
    noticed = desk.sees(9 * MINUTE, file=with_faults(WRONG, other))
    assert noticed is not None
    desk.says(noticed)
    second = desk.sees(TICK)
    assert second is not None and second.about != noticed.about


def test_a_clock_that_goes_back_counts_for_nothing() -> None:
    desk = at_work()
    desk.sees(5 * MINUTE, file=with_faults(WRONG))
    desk.now -= 3 * MINUTE
    waited, _ = desk.waits_for(20 * MINUTE) or (0, None)
    assert waited == pytest.approx(3 * MINUTE, abs=2 * TICK)


# -- pages ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "code", "url"),
    [
        ("rustc", "E0382", "https://doc.rust-lang.org/error_codes/E0382.html"),
        ("eslint", "no-undef", "https://eslint.org/docs/latest/rules/no-undef"),
        ("eslint", "@typescript-eslint/no-explicit-any", "https://typescript-eslint.io/rules/no-explicit-any"),
        ("shellcheck", "SC2086", "https://www.shellcheck.net/wiki/SC2086"),
        ("mypy", "arg-type", "https://mypy.readthedocs.io/en/stable/error_code_list.html#code-arg-type"),
        ("Ruff", "F401", "https://docs.astral.sh/ruff/rules/F401/"),
        (
            "Pylance", "reportArgumentType",
            "https://github.com/microsoft/pyright/blob/main/docs/configuration.md#reportArgumentType",
        ),
    ],
)
def test_the_page_of_those_who_report_the_error(source: str, code: str, url: str) -> None:
    page = page_about_error(source, code)
    assert page is not None and page.url == url


@pytest.mark.parametrize(
    ("source", "code"),
    [("ts", "2322"), ("eslint", "import/no-cycle"), ("eslint", "../../x"), ("rustc", "E0382/../x"), ("", "E0382")],
)
def test_no_page_is_guessed(source: str, code: str) -> None:
    assert page_about_error(source, code) is None


def test_the_narrower_topic_comes_first() -> None:
    found = page_about_topic(["Dynamic Programming", "Array", "Segment Tree"])
    assert found is not None and found[0] == "Segment Tree"


@pytest.mark.parametrize(
    ("source", "code", "message", "words"),
    [
        ("ts", "2304", "Cannot find name 'invoiceTotals'.", "TypeScript error TS2304"),
        ("csharp", "CS0246", "The type 'Invoice' could not be found", "C# error CS0246"),
        ("Pylance", "", "Import cycle through 'plans' was detected", "Python Import cycle through was detected"),
        ("Pylance", "", '"foo" is not defined', "Python is not defined"),
        ("java", "16777218", "Invoice cannot be resolved to a type", "Java Invoice cannot be resolved to a type"),
        ("", "", "/Users/somebody/work/a.c:3: error: expected ';'", "error: expected"),
        ("custom", "", "Cannot read ../secret/plan here\nsecond line", "custom Cannot read here"),
    ],
)
def test_a_search_leaves_out_what_only_their_code_contains(
    source: str, code: str, message: str, words: str
) -> None:
    assert search_for(source, code, message) == words


def test_a_search_is_no_paragraph() -> None:
    assert len(search_for("", "", "word " * 200)) <= 120


# -- what the programs have reported ----------------------------------------


def context(*tabs: TabInfo, title: str = "", app: str = "vscode") -> TaskContext:
    return TaskContext.model_validate(
        {
            "mode": "mixed", "active_app": app, "complexity_score": 0.0,
            "editor_context": EditorContext(
                file_path="/work/shop/parser.ts", visible_range=(70, 110),
                diagnostics=[
                    Diagnostic(severity="error", message="Wrong", line=88, column=0, source="ts", code="2322"),
                    Diagnostic(severity="warning", message="Odd", line=89, column=0, source=None, code=None),
                ],
            ),
            "browser_context": BrowserContext(
                active_tab_title=title, active_tab_url="", all_tabs=list(tabs),
            ),
        }
    )


def tab(number: int, title: str, *, active: bool = False, page: str = "x") -> TabInfo:
    return TabInfo(tab_id=number, title=title, url="https://example.org", page=page, is_active=active)


def test_a_look_takes_errors_and_the_tab_in_front() -> None:
    seen = look_at(
        context(tab(1, "One", active=True), tab(2, "Two", active=True), tab(3, "Three"), title="Two"),
        at=5.0, idle=12.0, goal="  Finish   it ",
    )
    assert seen.front == "editor" and seen.working and seen.present and seen.goal == "Finish it"
    assert seen.file == File("/work/shop/parser.ts", 70, 110, (Fault("Wrong", 88, "ts", "2322"),))
    assert seen.page is not None and seen.page.tab == 2
    assert [page.tab for page in seen.pages] == [1, 2, 3]


def test_if_it_cannot_be_told_which_tab_is_in_front_none_is() -> None:
    twins = (tab(1, "Same", active=True), tab(2, "Same", active=True))
    assert look_at(context(*twins, title="Same"), at=0, idle=0).page is None


def test_a_tab_that_could_not_be_found_again_is_not_offered() -> None:
    assert look_at(context(tab(1, "One", page="")), at=0, idle=0).pages == ()


def test_a_page_of_which_the_browser_says_nothing_is_none_for_any_rule() -> None:
    """It has letters on it, or somebody's money. Nobody is to be led there by its name."""

    letters = TabInfo(tab_id=1, title="", url="", page="letters", is_active=True)
    seen = look_at(context(letters, tab(2, "One", page="one"), app="chrome"), at=0, idle=0)
    assert (seen.page, [page.tab for page in seen.pages]) == (None, [2])


@pytest.mark.parametrize(
    ("idle", "working", "present"),
    [(0, True, True), (59, True, True), (61, False, True), (599, False, True), (601, False, False), (None, False, False)],
)
def test_who_is_there(idle: float | None, working: bool, present: bool) -> None:
    seen = look_at(context(), at=0, idle=idle)
    assert (seen.working, seen.present) == (working, present)


def test_kinds_of_pages_are_those_the_browser_names() -> None:
    known = set(TabInfo.model_fields["tab_type"].annotation.__args__)  # type: ignore[union-attr]
    assert known >= AWAY


# -- what Claude could be asked ----------------------------------------------


def test_of_an_error_claude_could_be_told_where_it_is_who_says_so_and_all_that_they_say() -> None:
    desk = at_work()
    wrong = Fault("borrow of moved value: `order`\nvalue used here\n  after move", 90, "rustc", "E0382")
    noticed = desk.sees(9 * MINUTE, file=with_faults(wrong))
    assert noticed is not None
    assert noticed.question == Question(
        "parser.ts, line 90 (rustc, E0382): borrow of moved value: `order` value used here after move",
        PARSER.path, 90,
    )  # fmt: skip
    assert Fault("no", 3).in_full == "line 3: no"
    assert Fault("no", 3, "ts").in_full == "line 3 (ts): no"


def test_of_a_problem_it_could_be_told_which_one_and_what_was_said_about_the_last_attempt() -> None:
    noticed = Desk().sees(TICK, front="browser", attempt=attempt(3))
    assert noticed is not None and noticed.question == Question(
        "Koko Eating Bananas, on LeetCode, filed under Binary Search. The last submission was judged"
        " “Wrong Answer”."
    )
    assert noticed.why_step == "The page is about the method, not about this problem."


# -- the card ---------------------------------------------------------------


def every_kind() -> Sequence[Noticed]:
    error = at_work()
    drift = set_out()
    scattered = Desk()
    others = tabs(9)
    scattered.sees(7 * MINUTE, front="browser", page=SPEC, pages=(SPEC, *others))
    found = [
        error.sees(9 * MINUTE, file=with_faults(WRONG)),
        Desk().sees(TICK, front="browser", attempt=attempt(3)),
        drift.sees(11 * MINUTE, front="browser", page=NEWS, working=False),
        [scattered.sees(20, page=page) for page in others][-1],
    ]
    assert all(found)
    return [noticed for noticed in found if noticed]


def test_whatever_is_noticed_can_be_done_with_one_press_and_taken_back() -> None:
    from cortex.application.clock import SYSTEM_CLOCK
    from cortex.services.consent.policy import ConsentPolicy
    from cortex.services.intervention_engine.manifest import build_action_manifest, check_manifest

    kinds = every_kind()
    assert {noticed.rule for noticed in kinds} == {"same error", "hard problem", "adrift", "scattered"}
    for noticed in kinds:
        plan = as_plan(noticed)
        assert len(plan.headline.split()) <= 15 and plan.situation_summary, noticed
        manifest = build_action_manifest(plan, consent_policy=ConsentPolicy(), clock=SYSTEM_CLOCK)
        check_manifest(manifest)
        assert manifest.action_count == 1, noticed.rule
