"""A request to Claude: nothing goes that was not on the screen, and nothing goes twice."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from cortex.apps.desktop_shell.views.claude.asking import NO_ANSWER, Asking
from cortex.apps.desktop_shell.views.claude.what_goes import Choice
from cortex.libs.schemas.views import RequestView
from cortex.scripts.desktop_scenes.claude import of_their_own, request

NOW = 1_797_949_680_000
SOME, FEWER = Choice(frozenset({"noticed", "editor_content"})), Choice(frozenset({"noticed"}))
WORDS = of_their_own("shown").words


@dataclass
class Post:
    """Cortex. It only writes down what it is asked."""

    said: list[tuple[Any, ...]] = field(default_factory=list)

    def prepare(self, letter: dict[str, Any]) -> None:
        self.said.append(("prepare", letter))

    def send(self, name: str) -> None:
        self.said.append(("send", name))

    def agree(self, name: str) -> None:
        self.said.append(("agree", name))

    def close(self, name: str) -> None:
        self.said.append(("close", name))

    @property
    def deeds(self) -> list[str]:
        return [" ".join(str(part) for part in one if isinstance(part, str)) for one in self.said]


class Desk:
    def __init__(self) -> None:
        self.now = NOW
        self.rev = 0
        self.post = Post()
        self.asking = Asking(self.post, clock=lambda: self.now)

    def document(self, state: str = "shown", name: str = "a", **changed: Any) -> RequestView:
        """The next one that Cortex has to say."""

        self.rev += 1
        return of_their_own(state, rev=self.rev, id=name, **changed)

    def tell(self, state: str = "shown", name: str = "a", **changed: Any) -> None:
        self.asking.hear(self.document(state, name, **changed))

    def reads(self, name: str = "a", choice: Choice = SOME, **changed: Any) -> None:
        """Somebody has asked for a request, has it before them, and has read it."""

        self.asking.show(choice)
        self.tell(name=name, **changed)
        self.now += Asking.UNREAD_MS

    @property
    def stands(self) -> tuple[str, str]:
        """How the one stands that is on the screen, and what is waited for."""

        view = self.asking.view
        return "" if view is None else view.phase, self.asking.waits


@pytest.fixture
def desk() -> Desk:
    return Desk()


# -- one after the other ----------------------------------------------------


def test_the_words_come_before_the_sending_and_the_answer_after(desk: Desk) -> None:
    desk.asking.confirm()
    assert desk.post.said == [], "there is nothing on the screen"
    desk.asking.show(SOME)
    desk.asking.confirm()
    assert desk.post.said == [("prepare", {**SOME.letter(), "about": "", "example": False})]
    assert desk.stands == ("", "to read")
    desk.tell()
    assert desk.stands == ("shown", "") and desk.asking.view is not None
    assert desk.asking.view.words == WORDS
    desk.now += 5_000
    desk.asking.confirm()
    assert desk.post.said[-1] == ("send", "a") and desk.asking.waits == "to send"
    desk.tell("on its way")
    assert desk.stands == ("sending", "to send")
    desk.tell("answered")
    assert desk.stands == ("answered", "")


def test_what_nobody_can_have_read_is_not_sent(desk: Desk) -> None:
    """The button to send stands where the button to show it stood. Whoever presses that several
    times, because nothing happens, has not agreed to anything."""

    desk.asking.show(SOME)
    desk.tell()
    for _ in range(5):
        desk.asking.confirm()
        desk.now += Asking.UNREAD_MS // 5
    assert desk.post.deeds == ["prepare"] and desk.stands == ("shown", "")
    desk.asking.confirm()
    assert desk.post.deeds == ["prepare", "send a"]


def test_nor_are_other_words_that_have_just_taken_their_place(desk: Desk) -> None:
    """Somebody lets one more kind of thing go along and presses the button at once."""

    desk.reads()
    desk.asking.show(FEWER)
    desk.asking.confirm()
    desk.tell(name="b", words="other words")
    desk.asking.confirm()
    assert desk.post.deeds == ["prepare", "prepare"]
    desk.now += Asking.UNREAD_MS
    desk.asking.confirm()
    assert desk.post.deeds[-1] == "send b"


def test_a_clock_that_was_set_back_does_not_hold_it_up(desk: Desk) -> None:
    desk.asking.show(SOME)
    desk.tell()
    desk.now -= 3_600_000
    desk.asking.confirm()
    assert desk.post.deeds[-1] == "send a"


def test_a_second_press_finds_nothing_to_send(desk: Desk) -> None:
    desk.reads()
    for _ in range(3):
        desk.asking.confirm()
    desk.tell("on its way")
    desk.asking.confirm()
    desk.tell("answered")
    desk.asking.confirm()
    assert desk.post.deeds == ["prepare", "send a"]


@pytest.mark.parametrize("state", ["too late", "no money left", "others look on"])
def test_what_cortex_has_no_button_for_is_not_sent(desk: Desk, state: str) -> None:
    desk.reads()
    desk.tell(state)
    desk.asking.confirm()
    assert desk.post.deeds == ["prepare"]


def test_what_has_no_words_is_not_sent_whatever_button_there_is(desk: Desk) -> None:
    desk.asking.show(SOME)
    desk.tell(words="")
    desk.now += Asking.UNREAD_MS
    desk.asking.confirm()
    assert desk.post.deeds == ["prepare"]


def test_an_example_is_agreed_to_and_never_sent(desk: Desk) -> None:
    desk.asking.begin(example=True)
    desk.asking.show(SOME)
    assert desk.post.said[-1][1]["example"] is True
    desk.tell("an example")
    desk.now += Asking.UNREAD_MS
    desk.asking.confirm()
    assert desk.post.deeds == ["prepare", "agree a"] and desk.asking.waits == "to send"
    desk.tell("put away")
    assert desk.stands == ("", "")


# -- the same anew ----------------------------------------------------------


def test_whoever_asks_for_the_same_anew_is_told_what_they_have_read(desk: Desk) -> None:
    desk.reads()
    assert desk.asking.known == "", "nobody has read anything before the first one"
    desk.tell("too late")
    desk.asking.show(SOME)
    desk.tell(name="b", words="other words")
    assert desk.asking.known == WORDS
    desk.asking.close()
    desk.asking.show(SOME)
    desk.tell(name="c", words="yet others")
    assert desk.asking.known == "", "it was not on the screen any more"


def test_what_somebody_has_before_them_stays_until_there_is_something_else(desk: Desk) -> None:
    """An editor may take a second to say what is in it. The switches that somebody is at must not
    go from under their pointer, and nothing can be sent meanwhile."""

    desk.reads()
    desk.asking.show(FEWER)
    desk.tell("being prepared", "b")
    assert desk.stands == ("shown", "to read") and desk.asking.view is not None
    assert desk.asking.view.words == WORDS
    desk.asking.confirm()
    assert "send a" not in desk.post.deeds
    desk.tell(name="b", words="fewer words")
    assert desk.stands == ("shown", "") and desk.asking.view.id == "b"


def test_whoever_has_nothing_before_them_sees_that_it_is_prepared(desk: Desk) -> None:
    desk.asking.show(SOME)
    desk.tell("being prepared")
    assert desk.stands == ("preparing", "to read")
    desk.tell()
    assert desk.stands == ("shown", "")


def test_nobody_reads_a_request_with_something_in_it_that_they_have_taken_out(desk: Desk) -> None:
    """Cortex is asked for one at a time, so the first answer may be to an older question."""

    desk.asking.show(SOME)
    desk.asking.show(FEWER)
    desk.asking.show(Choice(frozenset({"noticed"}), "and why?"))
    assert desk.post.deeds == ["prepare"], "it is still at the first one"
    desk.tell()
    assert desk.stands == ("", "to read"), "that is not what they want by now"
    assert desk.post.said[-1][1]["extra_context"] == "and why?" and len(desk.post.said) == 2
    desk.tell(name="b", words="fewer words")
    assert desk.stands == ("shown", "") and desk.asking.view is not None and desk.asking.view.id == "b"


def test_an_example_that_comes_late_does_not_stand_in_for_a_request(desk: Desk) -> None:
    """Somebody has asked for an example, gone back, and wants a request of their own."""

    desk.asking.begin(example=True)
    desk.asking.show(SOME)
    desk.asking.begin()
    desk.asking.show(SOME)
    assert desk.post.deeds == ["prepare"]
    desk.tell("an example")
    assert desk.stands == ("", "to read") and desk.post.said[-1][1]["example"] is False
    desk.tell(name="b")
    assert desk.stands == ("shown", "")


# -- somebody goes away -----------------------------------------------------


@pytest.mark.parametrize("state", ["shown", "too late", "answered", "it went for nothing"])
def test_whatever_somebody_leaves_cortex_forgets(desk: Desk, state: str) -> None:
    desk.reads()
    desk.tell(state)
    desk.asking.close()
    assert desk.post.deeds == ["prepare", "close a"] and desk.stands == ("", "")
    desk.asking.confirm()
    desk.asking.close()
    assert desk.post.deeds == ["prepare", "close a"]


@pytest.mark.parametrize("state", ["being prepared", "shown", "put away"])
def test_one_that_comes_after_somebody_has_gone_is_not_shown(desk: Desk, state: str) -> None:
    desk.asking.show(SOME)
    desk.asking.close()
    assert desk.asking.expects
    desk.tell(state)
    assert desk.stands == ("", "") and not desk.asking.expects
    assert desk.post.deeds == ["prepare", *([] if state == "put away" else ["close a"])]
    desk.tell()
    assert desk.stands == ("", ""), "nobody has asked for it here"


def test_the_end_of_the_one_before_is_no_answer_to_the_question_about_the_next(desk: Desk) -> None:
    """Whoever closes one and asks for another hears of the first one that it is gone."""

    desk.reads()
    desk.asking.begin()
    desk.asking.show(SOME)
    desk.tell("put away", "a")
    assert desk.stands == ("", "to read")
    desk.tell(name="b")
    assert desk.stands == ("shown", "") and "close b" not in desk.post.deeds


@pytest.mark.parametrize("name", ["b", ""])
def test_if_cortex_forgets_it_while_it_is_made_nobody_waits(desk: Desk, name: str) -> None:
    """Somebody has pressed Pause. Of what stands nowhere any more Cortex knows no name."""

    desk.asking.show(SOME)
    desk.tell("put away", name)
    assert desk.stands == ("", "") and not desk.asking.expects


def test_what_nobody_has_asked_for_here_is_none_of_ours(desk: Desk) -> None:
    """It belongs to the window about the suggestion on the card, and that has its own."""

    desk.tell(name="z")
    assert desk.stands == ("", "")
    desk.reads()
    desk.asking.hear(request("shown", rev=99, id="z"))
    assert desk.asking.view is not None and desk.asking.view.id == "a"
    assert desk.post.deeds == ["prepare"]


def test_one_that_somebody_has_asked_for_elsewhere_can_be_read_and_sent_here(desk: Desk) -> None:
    """They have pressed "Ask Claude" in the browser. The same kinds go along with the next one."""

    desk.reads()
    desk.asking.take(request("being prepared", rev=50, id="b"), SOME)
    assert desk.post.deeds[-1] == "close a" and desk.stands == ("preparing", "to read")
    desk.asking.hear(request("shown", rev=51, id="b"))
    desk.now += Asking.UNREAD_MS
    desk.asking.show(FEWER)
    assert desk.post.said[-1] == ("prepare", {**FEWER.letter(), "about": "int_1", "example": False})
    desk.asking.hear(request("shown", rev=52, id="c"))
    desk.now += Asking.UNREAD_MS
    desk.asking.confirm()
    assert desk.post.deeds[-1] == "send c"


# -- how it stands ----------------------------------------------------------


def test_an_older_document_is_old(desk: Desk) -> None:
    """Over HTTP the same answer comes a second time, and perhaps after the next one."""

    desk.reads()
    before = desk.document("on its way")
    desk.asking.confirm()
    desk.tell("answered")
    for old in (before, before.model_copy(update={"rev": desk.rev})):
        desk.asking.hear(old)
        assert desk.stands == ("answered", "")


def test_time_goes_on_while_somebody_reads_and_while_it_is_sent(desk: Desk) -> None:
    desk.reads()
    desk.tell("a minute is left")
    assert desk.asking.view is not None and desk.asking.view.note.startswith("Less than a minute")
    desk.asking.confirm()
    desk.tell("seconds are left")
    assert desk.asking.waits == "to send", "that is no answer to the press"


def test_others_who_look_on_interrupt_nothing(desk: Desk) -> None:
    """The words are back when they are gone, and by then somebody has read them already."""

    desk.reads()
    desk.tell("others look on")
    assert desk.asking.view is not None and desk.asking.view.words == ""
    desk.tell()
    desk.asking.confirm()
    assert desk.asking.known == "" and desk.post.deeds[-1] == "send a"


# -- nobody says anything ---------------------------------------------------


def test_if_nobody_makes_one_there_is_nothing_to_read(desk: Desk) -> None:
    desk.asking.show(SOME)
    desk.asking.hear_nothing()
    view = desk.asking.view
    assert view is not None and (view.phase, view.title) == ("nothing", "There is nothing to read.")
    assert (view.text, view.again, desk.asking.waits) == (NO_ANSWER, "Show it anew", "")
    desk.asking.show(SOME)
    assert desk.post.deeds == ["prepare", "prepare"]


@pytest.mark.parametrize(("begun", "title"), [
    (True, "Cortex can’t tell if it went."), (False, "It did not go."),
])
def test_if_nobody_says_what_came_of_it_that_is_said(desk: Desk, begun: bool, title: str) -> None:
    """It may have gone, unless nobody was there who could have sent it. What was to go can still
    be read."""

    desk.reads()
    desk.asking.confirm()
    desk.asking.hear_nothing("Cortex isn’t running on this Mac.", begun=begun)
    view = desk.asking.view
    assert view is not None and (view.phase, view.title, view.words) == ("failed", title, WORDS)
    assert view.text == "Cortex isn’t running on this Mac." and view.send == "" != view.again
    desk.asking.confirm()
    assert desk.post.deeds == ["prepare", "send a"]


def test_what_cortex_says_after_all_counts(desk: Desk) -> None:
    desk.reads()
    desk.asking.confirm()
    desk.asking.hear_nothing()
    desk.tell("answered")
    assert desk.stands == ("answered", "")


def test_nobody_is_told_of_a_silence_that_they_did_not_wait_through(desk: Desk) -> None:
    desk.asking.show(SOME)
    desk.asking.close()
    desk.asking.hear_nothing()
    assert desk.stands == ("", "") and not desk.asking.expects
    desk.reads(name="b")
    desk.asking.hear_nothing()
    assert desk.stands == ("shown", "")
