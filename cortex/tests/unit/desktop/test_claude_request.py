"""The page of one request: every word of it, what goes along, and what came back."""

from __future__ import annotations

import time

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.views.claude.asking import Asking
from cortex.apps.desktop_shell.views.claude.request import RequestPage
from cortex.apps.desktop_shell.views.claude.what_goes import KINDS, NOTICED
from cortex.apps.desktop_shell.views.settings.leaf import WIDEST
from cortex.libs.schemas.privacy import ContextSourceSelection
from cortex.scripts.desktop_scenes import LONG
from cortex.scripts.desktop_scenes.claude import answered, of_their_own
from cortex.tests.support.desktop import (
    assert_nothing_clipped,
    assert_order_follows_the_page,
    chain,
    notice_the_wait,
    picture,
    place,
    pump,
    spoken,
)
from cortex.tests.unit.desktop.request_desk import LEFT, Desk

WORDS = of_their_own("shown").words

# -- what goes along --------------------------------------------------------


def test_whoever_has_never_chosen_anything_has_the_list_before_them() -> None:
    """And nothing goes along until somebody chooses it. That is remembered."""

    desk = Desk(kinds={})
    desk.page.begin(desk.kinds)
    assert not any(desk.said[0][1]["selection"].values())
    desk.tell(kinds=(), along="Nothing yet.", send="", note="Choose what may go along.")
    along = desk.page.reading.along
    assert along.is_open and "Send it once" not in desk.words
    assert "Choose what may go along." in desk.words
    [switch] = [part for part in chain(desk.window) if spoken(part) == "Your goal"]
    QTest.mouseClick(switch, LEFT)
    assert desk.kinds == ContextSourceSelection(user_goal=True).model_dump()
    selection = desk.said[-1][1]["selection"]
    assert [name for name, on in selection.items() if on] == ["user_goal"]


def test_whoever_has_chosen_before_reads_that_in_a_line_and_can_change_it() -> None:
    desk = Desk()
    desk.reads()
    along, said = desk.page.reading.along, desk.words
    assert not along.is_open and said[said.index("What goes along") + 1] == (
        "What Cortex noticed, your goal, where you are in a file, code and errors, open tabs."
    )
    desk.press(along.change)
    said = desk.words
    assert along.is_open and "Done" in said and "In your own words." in said
    for kind in KINDS:
        assert kind.name in said and along.switches[kind.id].isChecked() is bool(desk.kinds.get(kind.id))
    desk.press(along.change)
    assert not along.is_open and desk.deeds == ["wanted"], "looking at it changes nothing"


def test_what_was_noticed_always_goes_with_a_question_about_it() -> None:
    """On the card somebody asks about just that, and an example is one of those requests."""

    desk = Desk(kinds={"user_goal": True})
    desk.reads("an example", example=True)
    letter = desk.said[0][1]
    assert letter["example"] and letter["selection"][NOTICED] and letter["selection"]["user_goal"]
    desk.press(desk.page.reading.along.change)
    said = desk.words
    assert said[said.index("What Cortex noticed") + 2] == "always"
    assert not desk.page.reading.along.switches[NOTICED].isVisible()
    assert "Add a note for this one request" not in said, "nobody reads those like it first"


def test_what_became_of_each_kind_stands_beside_it() -> None:
    desk = Desk()
    desk.reads("with a secret in it")
    assert any("One secret was taken out." in words for words in desk.words), "also while it is folded"
    desk.press(desk.page.reading.along.change)
    said = desk.words
    help = said[said.index("Code and errors") + 1]
    assert help == "The code in sight, at most 3,000 letters of it, and up to three errors. One secret was taken out."
    nothing_now = tuple(
        {**kind.model_dump(), "note": "There is nothing now" if kind.id == "user_goal" else ""}
        for kind in of_their_own("shown").kinds
    )
    desk.tell(kinds=nothing_now)
    said = desk.words
    assert said[said.index("Your goal") + 1] == "In your own words. There is nothing now."


def test_with_each_switch_the_request_is_another_and_what_is_new_stands_out() -> None:
    """Somebody sees at once what the switch has brought. What they are at stays where it is."""

    desk = Desk(kinds={"noticed": True})
    less = WORDS.partition("<CONTEXT>")[0]
    desk.reads(words=less)
    along = desk.page.reading.along
    assert along.is_open, "nobody has chosen anything but that yet"
    switch = along.switches["editor_metadata"]
    before = place(switch, desk.window)
    QTest.mouseClick(switch, LEFT)
    assert desk.deeds == ["wanted", "wanted"] and desk.said[-1][1]["selection"]["editor_metadata"]
    desk.tell("being prepared", "b")
    pieces = desk.page.reading.words.quoted.pieces
    assert "\n".join(piece.text() for piece in pieces) == less and "One moment." not in desk.words
    desk.press(desk.page.acts.send)
    assert "sent" not in desk.deeds, "that one is not to go any more"
    desk.tell(name="b")
    assert place(switch, desk.window) == before
    assert any(words.endswith("lines are new and stand out.") for words in desk.words)
    new = {piece.text() for piece in desk.page.reading.words.quoted.pieces if piece._ink == "ink"}
    assert "File: parser.py" in "\n".join(new) and less.split("\n")[1] not in "\n".join(new)


def test_a_note_goes_with_one_request_and_is_kept_nowhere() -> None:
    desk = Desk()
    desk.reads()
    along = desk.page.reading.along
    desk.press(along.change)
    along.note.line.setFocus()
    QTest.keyClicks(along.note.line, "why here?")
    assert desk.deeds == ["wanted"], "nobody is asked at each letter"
    QTest.keyClick(along.note.line, Qt.Key.Key_Return)
    assert desk.said[-1][1]["extra_context"] == "why here?" and desk.deeds == ["wanted", "wanted"]
    assert desk.said[-1][1]["selection"]["extra_context"] and "why here?" not in str(desk.kinds)
    along._typing.stop()
    QTest.keyClick(along.note.line, Qt.Key.Key_Return)
    assert desk.deeds == ["wanted", "wanted"], "the same once more is none"
    desk.tell(name="b")
    desk.press(desk.page.acts.leave)
    desk.page.begin(desk.kinds)
    assert along.note.text == "" and desk.said[-1][1]["extra_context"] == ""


def test_after_a_while_without_another_letter_the_note_is_among_the_words() -> None:
    desk = Desk()
    desk.reads()
    note = desk.page.reading.along.note
    desk.press(desk.page.reading.along.change)
    QTest.keyClicks(note.line, "why?")
    typing = desk.page.reading.along._typing
    assert typing.isActive() and typing.interval() == 600
    typing.stop()
    typing.timeout.emit()
    assert desk.said[-1][1]["extra_context"] == "why?"


def test_the_note_takes_no_more_than_goes() -> None:
    """Whoever writes on would think that all of it goes."""

    along = Desk().page.reading.along
    along.note.line.insert("x" * 5_000)
    assert along.note.text == along.choice.words == "x" * 2_000


# -- reading ----------------------------------------------------------------


def test_every_word_that_would_go_can_be_read() -> None:
    desk = Desk()
    desk.reads("long")
    seen, words = " ".join(desk.words), of_their_own("long").words
    assert words.count("\n") > 100
    for line in words.split("\n"):
        assert line.strip() in seen, line
    assert_nothing_clipped(desk.window)


def test_every_word_is_shown_as_it_would_go() -> None:
    odd = f"{WORDS}\n\n   three spaces, a tab\t, <b>no markup</b>, 中文, and [REDACTED:AWS_KEY]  "
    desk = Desk()
    desk.reads(words=odd)
    assert "\n".join(piece.text() for piece in desk.page.reading.words.quoted.pieces) == odd


def test_down_the_page_come_what_goes_the_words_and_who_keeps_them_how_long() -> None:
    desk = Desk()
    desk.reads()
    said = desk.words
    goes, keep = said.index("What goes along"), said.index("How long they keep it")
    [last] = [at for at, words in enumerate(said) if "</CONTEXT>" in words]
    assert goes < last < keep
    assert "Anthropic deletes what it gets and what Claude answers within 30 days." in said[keep + 1]


def test_a_new_request_begins_at_its_beginning() -> None:
    desk = Desk(height=400)
    desk.reads()
    bar = desk.page.reading.verticalScrollBar()
    for state in ("on its way", "it went for nothing"):
        bar.setValue(bar.maximum())
        assert bar.value() > 0
        desk.tell(state)
        assert bar.value() == 0
    bar.setValue(bar.maximum())
    desk.reads(name="b")
    assert bar.value() == 0


def test_the_minutes_that_go_by_move_nobody() -> None:
    desk = Desk(height=400)
    desk.reads()
    bar = desk.page.reading.verticalScrollBar()
    bar.setValue(bar.maximum())
    at = bar.value()
    for state in ("a minute is left", "seconds are left", "too late"):
        desk.tell(state)
        assert bar.value() == at > 0


def test_the_words_stand_between_two_lines_of_their_own() -> None:
    desk = Desk()
    desk.reads()
    quoted = desk.page.reading.words.quoted
    drawn = picture(quoted)
    for y in (0, quoted.height() - 1):
        assert {drawn.pixelColor(x, y).rgba() for x in range(quoted.width())} == {DAY.rule.rgba()}


def test_the_longest_request_there_can_be_is_shown_to_its_last_letter() -> None:
    """Cortex sends 24,000 letters at the most. What cannot be read here must not go."""

    lines: list[str] = []
    size = 0
    while size < 24_000:
        lines.append(f"    result_{len(lines)} = compute({len(lines)}, 'some words')  # and why")
        size += len(lines[-1]) + 1
    long = "\n".join(lines)[:24_000]
    desk = Desk()
    began = time.monotonic()
    desk.reads(words=long)
    assert time.monotonic() - began < 5
    whole = desk.page.reading.words.quoted
    assert "\n".join(piece.text() for piece in whole.pieces) == long
    assert whole.height() >= 17 * len(lines), "no line is without its height"
    bar = desk.page.reading.verticalScrollBar()
    bar.setValue(bar.maximum())
    pump()
    last = place(whole.pieces[-1], desk.window)
    assert last.bottom() < place(desk.page.acts, desk.window).top(), "the last line comes into sight"


def test_every_line_keeps_its_place_and_its_spaces() -> None:
    """In code an indent is a word."""

    desk = Desk()
    desk.reads(words="if a:\n    b()\n\n\n        c()\n" + "\n".join("x" * n for n in range(1, 30)))
    pieces = desk.page.reading.words.quoted.pieces
    assert "\n".join(piece.text() for piece in pieces).startswith("if a:\n    b()\n\n\n        c()\n")
    lefts = [shape.boundingRect().translated(at).left() for shape, at in pieces[0].block.letters]
    assert min(lefts) < 2 and pieces[0].block.height == 16 * 17


def test_the_buttons_say_what_each_does_and_there_is_one_main_one() -> None:
    desk = Desk()
    desk.reads()
    assert desk.buttons() == ["Change", "Read their rules", "Send it once", "Back"]
    assert "It can cost five cents at most." in desk.words
    desk.press(desk.page.acts.send)
    assert desk.said[-1] == ("sent", f"ctx_{'a' * 40}")
    assert desk.page.acts.send.busy
    notice_the_wait(desk.window)
    assert "Sending it…" in desk.words
    desk.tell("on its way")
    assert desk.buttons() == ["Read their rules"], "nobody can go back to before it, or change it"
    desk.tell("answered")
    assert desk.words[:4] == [
        "Claude has answered.", "This is what came back. Nothing on this Mac was changed by it.",
        "HEADER did not match this line.",
        "re.match returns None when nothing matches, so look at found before you ask it for a group.",
    ]
    assert desk.buttons() == ["Open it", "Back"]
    desk.press(desk.page.acts.leave)
    assert not desk.page.is_open and desk.deeds == ["wanted", "sent", "closed"]


def test_what_somebody_agrees_to_is_an_example_and_the_button_says_so() -> None:
    desk = Desk()
    desk.reads("an example", example=True)
    said = " ".join(desk.words)
    assert "Claude would get such things, unread." in said and "it does not go" in said
    assert desk.buttons() == ["Change", "Read their rules", "Go ahead", "Back"]
    desk.press(desk.page.acts.send)
    assert desk.said[-1] == ("agreed", f"ctx_{'a' * 40}") and "sent" not in desk.deeds
    notice_the_wait(desk.window)
    assert "One moment…" in desk.words and "Sending it…" not in desk.words
    desk.tell("put away")
    assert not desk.page.is_open


@pytest.mark.parametrize(("state", "says"), [
    ("too late", "Its time is over. Nothing was sent."),
    ("no money left", "There is no room for it below your limit for 24 hours."),
    ("nothing to read", "Cortex is paused, so it does not know what is in front of you."),
    ("others look on", "Others may see this screen."),
])
def test_what_cannot_be_sent_has_no_button_for_it(state: str, says: str) -> None:
    desk = Desk()
    desk.reads(state)
    assert "Send it once" not in desk.buttons() and says in desk.words
    assert not desk.page.acts.send.isVisible()


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    found: list[str] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: found.append(url.toString()))
    return found


def test_the_address_of_the_rules_has_to_prove_whose_it_is(opened: list[str]) -> None:
    desk = Desk()
    desk.reads()
    rules = desk.page.reading.words.rules
    desk.press(rules)
    assert opened == [of_their_own("shown").rules]
    desk.reads(name="b", rules="http://docs.example/keeps.html")
    assert not rules.isVisible()
    rules.click()
    assert len(opened) == 1


def test_the_page_that_claude_names_can_be_opened_and_the_answer_stays(opened: list[str]) -> None:
    desk = Desk()
    desk.sends()
    desk.tell("answered")
    said = desk.words
    assert said.index("docs.python.org") == said.index("re.match in the Python docs") + 1, "by its real name"
    [there] = [part for part in chain(desk.window) if spoken(part) == "re.match in the Python docs, Open it"]
    QTest.mouseClick(there, LEFT)
    assert opened == ["https://docs.python.org/3/library/re.html"]
    assert "Claude has answered." in desk.words


def test_the_step_that_claude_suggests_is_there_to_its_last_word() -> None:
    desk = Desk(400, 500)
    desk.sends()
    desk.tell("answered", **answered("A headline", "And why.", LONG))
    assert LONG in " ".join(desk.words)
    assert_nothing_clipped(desk.window)


def test_an_address_that_proves_nothing_cannot_be_opened(opened: list[str]) -> None:
    """Also if whoever has composed the document has missed it."""

    desk = Desk()
    desk.sends()
    reply = of_their_own("answered").reply
    assert reply is not None
    unsafe = reply.model_copy(update={"address": "https://docs.python.org@evil.example/", "where": ""})
    desk.tell("answered", reply=unsafe.model_dump())
    assert "re.match in the Python docs" in desk.words and "docs.python.org" not in " ".join(desk.words)
    assert desk.buttons() == ["Back"] and opened == []


# -- the same request anew --------------------------------------------------


def anew(words: str) -> Desk:
    """Somebody has read one, its time was over, and they have asked for it once more."""

    desk = Desk()
    desk.reads()
    desk.tell("too late")
    desk.press(desk.page.acts.again)
    desk.tell(name="b", words=words)
    desk.later += Asking.UNREAD_MS
    return desk


def test_whoever_reads_the_same_words_a_second_time_is_told_so() -> None:
    desk = anew(WORDS)
    assert "The same words as before." in desk.words
    assert {piece._ink for piece in desk.page.reading.words.quoted.pieces} == {"ink"}
    desk.press(desk.page.acts.send)
    assert desk.said[-1] == ("sent", f"ctx_{'b' * 40}")


def test_also_whoever_has_closed_it_in_between_is_told_so() -> None:
    """Of what they have read in another window, or an hour ago, only Cortex knows."""

    desk = Desk()
    desk.reads()
    assert "The same words as before." not in desk.words
    desk.press(desk.page.acts.leave)
    desk.reads(name="b", same=True)
    assert "The same words as before." in desk.words


def test_of_other_words_what_is_new_stands_out_to_see_and_to_hear() -> None:
    desk = anew(WORDS.replace("eight minutes", "nine minutes"))
    assert "One line is new and stands out." in desk.words
    pieces = desk.page.reading.words.quoted.pieces
    [new] = [piece for piece in pieces if piece._ink == "ink"]
    assert new.text() == "The same error for nine minutes."
    assert new.accessibleName() == "New: The same error for nine minutes."
    known = [piece for piece in pieces if piece is not new]
    assert {piece._ink for piece in known} == {"ink_3"} and not any(piece.accessibleName() for piece in known)
    assert "\n".join(piece.text() for piece in pieces) == WORDS.replace("eight minutes", "nine minutes")


# -- coming and going -------------------------------------------------------


@pytest.mark.parametrize("reading", [True, False])
def test_nobody_can_send_what_nobody_sees(reading: bool) -> None:
    """Whether the window was closed before the request came or after."""

    desk = Desk()
    if reading:
        desk.reads()
        desk.window.close()
        pump()
    else:
        desk.page.begin(desk.kinds)
        desk.window.close()
        desk.tell()
    assert desk.deeds == ["wanted", "closed"] and not desk.page.is_open


def test_what_was_sent_is_told_to_whoever_comes_back() -> None:
    desk = Desk()
    desk.sends()
    desk.window.close()
    pump()
    desk.tell("answered")
    desk.window.show()
    pump()
    assert "Claude has answered." in desk.words


@pytest.mark.parametrize(("width", "height"), [(400, 300), (1400, 900)])
def test_it_holds_at_every_size(width: int, height: int) -> None:
    desk = Desk(width, height)
    desk.reads(words=WORDS + "\n" + "x" * 3000 + "\n" + "把分布式系统那一章写完。" * 40)
    assert_nothing_clipped(desk.window)
    acts = desk.page.acts
    assert acts.send.mapTo(desk.window, QPoint(0, 0)).y() < height, "the buttons are always there"
    assert acts.width() <= WIDEST and desk.page.reading.content.width() <= WIDEST
    desk.press(desk.page.reading.along.change)
    assert_nothing_clipped(desk.window)


def test_a_page_that_was_never_shown_is_no_trouble() -> None:
    page = RequestPage(lambda kinds: None)
    page.begin({"noticed": True})
    page.apply(of_their_own("shown"))
    assert page.is_open
    pump()
    assert not page.is_open
    assert isinstance(page, QWidget)


def test_the_page_is_read_before_the_buttons_under_it() -> None:
    desk = Desk()
    desk.reads()
    assert_order_follows_the_page(desk.window)
    assert desk.words.index("This is what Claude would get.") < desk.words.index("Send it once")
