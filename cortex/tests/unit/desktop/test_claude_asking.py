"""A request to Claude: nothing goes that was not on the screen, and nothing goes twice."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from cortex.apps.desktop_shell.views.claude.asking import Asking
from cortex.apps.desktop_shell.views.claude.outcome import NO_ANSWER, UNREADABLE
from cortex.apps.desktop_shell.views.claude.what_goes import NOTE, Choice
from cortex.scripts.desktop_scenes.claude import CHOSEN, PHRASE, WORDS, answer, preview

NOW = 1_797_949_680_000
SOME = Choice(frozenset(CHOSEN))


@dataclass
class Post:
    """Who prepares and sends. It only writes down what it is asked."""

    said: list[tuple[Any, ...]] = field(default_factory=list)

    def prepare(self, letter: dict[str, Any]) -> None:
        self.said.append(("prepare", letter))

    def give_back(self, name: str) -> None:
        self.said.append(("give back", name[4]))

    def send(self, name: str, phrase: str) -> None:
        self.said.append(("send", name[4], phrase))

    @property
    def deeds(self) -> list[str]:
        return [" ".join(str(part) for part in one[:2] if isinstance(part, str)) for one in self.said]


class Desk:
    def __init__(self) -> None:
        self.now = NOW
        self.post = Post()
        self.asking = Asking(self.post, now=lambda: self.now)

    @property
    def phase(self) -> str:
        return self.asking.phase

    def prepared(self, name: str = "a", *, seconds: float = 60, choice: Choice = SOME, **more: Any) -> dict[str, Any]:
        made = preview(name=name, kinds=tuple(choice.kinds), **more)
        made["expires_at_unix_ms"] = round(self.now + 1000 * seconds)
        made["selection"][NOTE] = bool(choice.words)
        return made

    def shows(self, name: str = "a", choice: Choice = SOME, *, read: bool = True, **more: Any) -> None:
        """Somebody has a request before them, and has ``read`` it."""

        self.asking.choose(choice)
        self.asking.show()
        self.asking.hear_prepared(self.prepared(name, choice=choice, **more))
        if read:
            self.now += Asking.UNREAD_MS


@pytest.fixture
def desk() -> Desk:
    return Desk()


# -- one after the other ----------------------------------------------------


def test_the_words_come_before_the_sending_and_the_answer_after(desk: Desk) -> None:
    desk.asking.choose(SOME)
    desk.asking.confirm()
    assert desk.post.said == [], "there is nothing on the screen"
    desk.asking.show()
    desk.asking.confirm()
    assert desk.post.said == [("prepare", SOME.letter())] and desk.phase == "preparing"
    desk.asking.hear_prepared(desk.prepared())
    assert desk.phase == "reading" and desk.asking.prepared is not None
    assert desk.asking.prepared.words == WORDS
    desk.now += 5_000
    desk.asking.confirm()
    assert desk.post.said[-1] == ("send", "a", PHRASE) and desk.phase == "sending"
    desk.asking.hear_answer(answer())
    assert desk.phase == "answered" and desk.asking.answer is not None
    assert desk.asking.answer.where == "docs.python.org"


def test_what_nobody_can_have_read_is_not_sent(desk: Desk) -> None:
    """The button to send stands where the button to show it stood. Whoever presses that several
    times, because nothing happens, has not agreed to anything."""

    desk.shows(read=False)
    for _ in range(5):
        desk.asking.confirm()
        desk.now += Asking.UNREAD_MS // 5
    assert desk.post.deeds == ["prepare"] and desk.phase == "reading"
    desk.asking.confirm()
    assert desk.post.deeds == ["prepare", "send a"]


def test_a_clock_that_was_set_back_does_not_hold_it_up(desk: Desk) -> None:
    desk.shows(read=False)
    desk.now -= 3_600_000
    desk.asking.confirm()
    assert desk.phase == "sending"


def test_a_second_press_finds_nothing_to_send(desk: Desk) -> None:
    desk.shows()
    for _ in range(3):
        desk.asking.confirm()
    desk.asking.hear_answer(answer())
    desk.asking.confirm()
    assert desk.post.deeds == ["prepare", "send a"]


def test_after_its_time_it_can_be_read_and_not_sent(desk: Desk) -> None:
    desk.shows()
    desk.now += 60_000
    desk.asking.confirm()
    assert desk.phase == "over" and desk.asking.prepared is not None
    assert desk.post.deeds == ["prepare", "give back a"]
    desk.asking.confirm()
    assert "send a" not in desk.post.deeds
    desk.asking.show()
    desk.asking.hear_prepared(desk.prepared("b"))
    assert desk.phase == "reading"


def test_one_that_came_too_late_can_only_be_read(desk: Desk) -> None:
    """The Mac may have slept in between."""

    desk.shows(seconds=-1)
    assert desk.phase == "over" and desk.post.deeds == ["prepare", "give back a"]


def test_whoever_asks_for_the_same_anew_is_told_what_they_have_read(desk: Desk) -> None:
    desk.shows()
    assert desk.asking.known == "", "nobody has read anything before the first one"
    desk.now += 60_000
    desk.asking.expire()
    desk.asking.show()
    desk.asking.hear_prepared(desk.prepared("b", words="other words"))
    assert desk.asking.known == WORDS
    desk.asking.back()
    desk.asking.show()
    assert desk.asking.known == "", "it was not on the screen any more"


@pytest.mark.parametrize("leaving", ["back", "show"])
def test_whatever_is_not_sent_is_given_back(desk: Desk, leaving: str) -> None:
    desk.shows()
    getattr(desk.asking, leaving)()
    assert "give back a" in desk.post.deeds and desk.asking.prepared is None
    desk.asking.confirm()
    assert "send a" not in desk.post.deeds


def test_what_was_sent_is_not_given_back(desk: Desk) -> None:
    desk.shows()
    desk.asking.confirm()
    desk.asking.hear_answer(answer())
    desk.asking.back()
    assert desk.post.deeds == ["prepare", "send a"] and desk.phase == "choosing"


def test_one_that_comes_after_somebody_has_gone_is_given_back(desk: Desk) -> None:
    desk.asking.choose(SOME)
    desk.asking.show()
    desk.asking.back()
    desk.asking.hear_prepared(desk.prepared())
    assert desk.post.deeds == ["prepare", "give back a"] and desk.phase == "choosing"
    assert desk.asking.prepared is None


def test_one_that_another_window_has_asked_for_is_left_to_it(desk: Desk) -> None:
    """Whoever carries the requests tells every window about each of them."""

    desk.asking.hear_prepared(desk.prepared("z"))
    assert desk.post.said == [] and desk.phase == "choosing"
    desk.shows()
    desk.asking.hear_prepared(desk.prepared("z"))
    assert desk.post.deeds == ["prepare"] and desk.phase == "reading"
    assert desk.asking.prepared is not None and desk.asking.prepared.id == desk.prepared("a")["preview_id"]
    desk.asking.hear_prepared({"preview_id": desk.prepared("z")["preview_id"]})
    assert desk.post.deeds == ["prepare"], "nor is one that nobody can read"


def test_nobody_reads_a_request_with_something_in_it_that_they_have_taken_out(desk: Desk) -> None:
    """Cortex takes one at a time and drops a second one, so the first answer may be to an older
    question."""

    fewer = Choice(frozenset({"noticed"}))
    desk.asking.choose(SOME)
    desk.asking.show()
    desk.asking.back()
    desk.asking.choose(fewer)
    desk.asking.show()
    assert desk.post.deeds == ["prepare"], "it is still at the first one"
    desk.asking.hear_prepared(desk.prepared("a"))
    assert desk.phase == "preparing" and desk.post.deeds == ["prepare", "give back a"]
    desk.asking.prepare()
    assert desk.post.said[-1] == ("prepare", fewer.letter())
    desk.asking.hear_prepared(desk.prepared("b", choice=fewer))
    assert desk.phase == "reading" and desk.asking.prepared is not None
    assert [kind.name for kind in desk.asking.prepared.kinds] == ["What Cortex noticed"]


def test_an_answer_that_comes_after_all_does_not_stand_in_for_another(desk: Desk) -> None:
    fewer = Choice(frozenset({"noticed"}))
    desk.asking.choose(SOME)
    desk.asking.show()
    desk.asking.cannot_prepare(NO_ANSWER)
    desk.asking.choose(fewer)
    desk.asking.show()
    desk.asking.hear_prepared(desk.prepared("a", choice=SOME))
    assert desk.phase == "choosing" and desk.asking.prepared is None
    assert desk.post.deeds[-1] == "give back a" and desk.asking.why_not == NO_ANSWER


def test_one_that_comes_when_nobody_waits_any_more_is_given_back_once(desk: Desk) -> None:
    desk.asking.choose(SOME)
    desk.asking.show()
    desk.asking.cannot_prepare(NO_ANSWER)
    desk.asking.hear_prepared(desk.prepared("a"))
    assert desk.post.deeds == ["prepare", "give back a"]
    desk.asking.hear_prepared(desk.prepared("z"))
    assert desk.post.deeds == ["prepare", "give back a"], "this one belongs to another window"


def test_what_cannot_be_read_cannot_be_sent(desk: Desk) -> None:
    desk.asking.choose(SOME)
    desk.asking.show()
    desk.asking.hear_prepared({**desk.prepared(), "outbound_user_prompt": None})
    assert desk.phase == "choosing" and desk.asking.why_not == UNREADABLE
    assert desk.post.deeds == ["prepare", "give back a"]
    desk.asking.show()
    desk.asking.hear_prepared({})
    assert desk.asking.why_not == UNREADABLE
    assert desk.post.deeds == ["prepare", "give back a", "prepare"], "it has no name that could be given back"


@pytest.mark.parametrize(("reason", "said"), [
    ("credentials_missing", "Claude needs a key or a sign-in first."),
    ("Cortex is paused", "it does not know what is in front of you"),
    ("HTTP 500: traceback", NO_ANSWER),
])
def test_why_there_is_nothing_to_read_is_said_in_words(desk: Desk, reason: str, said: str) -> None:
    desk.asking.choose(SOME)
    desk.asking.show()
    desk.asking.cannot_prepare(reason)
    assert desk.phase == "choosing" and said in desk.asking.why_not
    desk.asking.choose(Choice())
    assert desk.asking.why_not == "", "it was about what was chosen then"


# -- what came of it --------------------------------------------------------


def test_an_answer_counts_once_and_only_to_what_was_sent(desk: Desk) -> None:
    desk.shows("b")
    desk.asking.hear_answer({**answer(), "preview_id": desk.prepared("b")["preview_id"]})
    assert desk.phase == "reading", "nobody has sent anything"
    desk.asking.confirm()
    desk.asking.hear_answer(answer())
    assert desk.phase == "sending", "this one was about another request"
    desk.asking.hear_answer({**answer(), "preview_id": desk.prepared("b")["preview_id"]})
    assert desk.phase == "answered"


def test_success_and_failure_are_never_mixed(desk: Desk) -> None:
    desk.shows()
    desk.asking.confirm()
    desk.asking.hear_no_answer("out_of_time")
    assert desk.phase == "failed" and desk.asking.trouble is not None and desk.asking.answer is None
    desk.shows()
    desk.asking.confirm()
    desk.asking.hear_answer(answer())
    assert desk.asking.answer is not None and desk.asking.trouble is None
    desk.asking.hear_no_answer("out_of_time")
    assert desk.phase == "answered", "the late failure of an older one"


@pytest.mark.parametrize(("went", "title"), [
    (None, "Cortex can’t tell if it went."), (False, "It did not go."),
    (True, "It went, and nothing came of it."),
])
def test_whether_it_went_is_taken_from_cortex_if_it_says_so(desk: Desk, went: bool | None, title: str) -> None:
    desk.shows()
    desk.asking.confirm()
    desk.asking.hear_no_answer("out_of_time", went)
    assert desk.asking.trouble is not None and desk.asking.trouble.title == title


def test_an_answer_that_cannot_be_read_did_not_change_anything(desk: Desk) -> None:
    desk.shows()
    desk.asking.confirm()
    desk.asking.hear_answer({"preview_id": desk.prepared()["preview_id"], "plan": {"headline": 3}})
    assert desk.phase == "failed" and desk.asking.trouble is not None
    assert desk.asking.trouble.title == "It went, and nothing came of it."
