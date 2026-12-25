"""The page of one request: what it is for, every word of it, and what can be pressed under it."""

from __future__ import annotations

import time

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QDesktopServices

from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.views.claude.model import ABOUT_CODE
from cortex.apps.desktop_shell.views.claude.request import RequestPage
from cortex.apps.desktop_shell.views.settings.leaf import SIDE, WIDEST
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.schemas.settings import Chosen, SettingsAct
from cortex.scripts.desktop_scenes.claude import request
from cortex.tests.support.desktop import (
    assert_nothing_clipped,
    assert_order_follows_the_page,
    notice_the_wait,
    picture,
    place,
    pump,
)
from cortex.tests.unit.desktop.request_desk import Desk

WORDS = request("shown").words

# -- reading ----------------------------------------------------------------


def test_down_the_page_come_what_it_is_for_the_switch_the_words_and_who_keeps_them() -> None:
    desk = Desk()
    desk.reads()
    said = desk.words
    in_order = [
        "This is what Claude would get.",
        "Claude may have something better for the error on the card. If so, that comes on the card instead.",
        "The code in sight", ABOUT_CODE,
        "Anthropic deletes it within 30 days. It can cost five cents at most.",
        "Read their rules", "Send it once", "Back",
    ]  # fmt: skip
    at = [said.index(words) for words in in_order]
    assert at == sorted(at)
    [words] = [at for at, piece in enumerate(said) if piece.startswith("The same error for eight minutes.")]
    assert at[3] < words < at[4]
    assert_order_follows_the_page(desk.window)


def test_every_word_that_would_go_can_be_read() -> None:
    desk = Desk()
    desk.reads("long")
    seen, words = " ".join(desk.words), request("long").words
    assert words.count("\n") > 100
    for line in words.split("\n"):
        assert line.strip() in seen, line
    assert_nothing_clipped(desk.window)


def test_every_word_is_shown_as_it_would_go() -> None:
    odd = f"{WORDS}\n\n   three spaces, a tab\t, <b>no markup</b>, 中文, and [REDACTED:AWS_KEY]  "
    desk = Desk()
    desk.reads(words=odd)
    assert "\n".join(piece.text() for piece in desk.page.reading.words.pieces) == odd


def test_a_new_request_begins_at_its_beginning() -> None:
    desk = Desk(height=300)
    desk.reads()
    bar = desk.page.reading.verticalScrollBar()
    for state in ("on its way", "it went for nothing"):
        bar.setValue(bar.maximum())
        assert bar.value() > 0
        desk.tell(state)
        assert bar.value() == 0


def test_that_its_time_is_over_moves_nobody() -> None:
    desk = Desk(height=300)
    desk.reads()
    bar = desk.page.reading.verticalScrollBar()
    bar.setValue(40)
    desk.tell("too late")
    assert bar.value() == 40


def test_the_words_stand_between_two_lines_of_their_own() -> None:
    desk = Desk()
    desk.reads()
    quoted = desk.page.reading.words
    drawn = picture(quoted)
    for y in (0, quoted.height() - 1):
        assert {drawn.pixelColor(x, y).rgba() for x in range(quoted.width())} == {DAY.rule.rgba()}


def test_the_longest_request_there_can_be_is_shown_to_its_last_letter() -> None:
    """Cortex sends 9,000 letters at the most. What cannot be read here must not go."""

    lines: list[str] = []
    while sum(map(len, lines)) < 9_000:
        lines.append(f"{len(lines)}  result_{len(lines)} = compute({len(lines)}, 'some words')")
    long = "\n".join(lines)
    desk = Desk()
    began = time.monotonic()
    desk.reads(words=long)
    assert time.monotonic() - began < 5
    whole = desk.page.reading.words
    assert "\n".join(piece.text() for piece in whole.pieces) == long
    assert whole.height() >= 17 * len(lines), "no line is without its height"
    bar = desk.page.reading.verticalScrollBar()
    bar.setValue(bar.maximum())
    pump()
    last = place(whole.pieces[-1], desk.window)
    assert last.bottom() < place(desk.page.send, desk.window).top(), "the last line comes into sight"


def test_every_line_keeps_its_place_and_its_spaces() -> None:
    """In code an indent is a word."""

    desk = Desk()
    desk.reads(words="if a:\n    b()\n\n\n        c()\n" + "\n".join("x" * n for n in range(1, 30)))
    pieces = desk.page.reading.words.pieces
    assert "\n".join(piece.text() for piece in pieces).startswith("if a:\n    b()\n\n\n        c()\n")
    lefts = [shape.boundingRect().translated(at).left() for shape, at in pieces[0].block.letters]
    assert min(lefts) < 2 and pieces[0].block.height == 16 * 17


# -- the code in sight ------------------------------------------------------


def test_the_switch_changes_the_setting_and_what_stands_there_follows() -> None:
    desk = Desk()
    desk.reads("without the code")
    code = desk.page.reading.code
    assert code.isVisible() and not code.target.isChecked()
    before = place(code, desk.window)
    desk.switches_the_code()
    assert desk.changed == [{"claude_code": True}] and desk.acts == ["show"], "Cortex makes it anew by itself"
    Chosen.model_validate(SettingsAct(change=desk.changed[0]).change)
    assert not any("found = HEADER.match(line)" in words for words in desk.words)
    desk.press(desk.page.send)
    assert desk.acts == ["show"], "that one is not to go any more"
    desk.tell("shown", "b")
    assert any("found = HEADER.match(line)" in words for words in desk.words)
    assert place(code, desk.window) == before, "what they are at stays where it is"
    desk.later += 1_000
    desk.press(desk.page.send)
    assert desk.pressed[-1] == ("send", f"ask_{'b' * 40}")


def test_beside_the_switch_stands_what_nobody_would_expect() -> None:
    desk = Desk(about="")
    desk.reads("without any code there")
    said = desk.words
    assert said[said.index("The code in sight") + 1] == "There is none now that belongs to it."
    desk.tell("an example with lines that are made up", "b")
    said = desk.words
    assert said[said.index("The code in sight") + 1] == "There is none now, so these lines are made up."
    desk.tell("an example with the code", "c")
    assert ABOUT_CODE in desk.words


@pytest.mark.parametrize("state", ["about a problem", "on its way", "it did not go", "nothing to read"])
def test_there_is_no_switch_where_it_would_do_nothing(state: str) -> None:
    desk = Desk()
    desk.reads(state)
    assert "The code in sight" not in desk.words and not desk.page.reading.code.isVisible()


def test_a_secret_that_was_taken_out_is_said_under_the_words() -> None:
    desk = Desk()
    desk.reads("with a secret in it")
    said = desk.words
    words = next(at for at, piece in enumerate(said) if "[REDACTED:SECRET]" in piece)
    assert words < said.index("One secret was taken out.") < said.index("Send it once")


# -- what can be pressed ----------------------------------------------------


def test_the_buttons_say_what_each_does_and_there_is_one_main_one() -> None:
    desk = Desk()
    desk.reads()
    assert desk.buttons() == ["Read their rules", "Send it once", "Back"]
    desk.press(desk.page.send)
    assert desk.pressed == [("show", ""), ("send", f"ask_{'a' * 40}")]
    assert desk.page.send.busy
    notice_the_wait(desk.window)
    assert "Sending it…" in desk.words
    desk.tell("on its way")
    assert desk.buttons() == ["Read their rules"], "nobody can go back to before it, or change it"
    desk.tell("it went for nothing")
    assert desk.words[:2] == [
        "It went, and nothing came of it.", "Claude knows nothing that would help more.",
    ]  # fmt: skip
    assert desk.buttons() == ["Back"]
    desk.press(desk.page.leave)
    assert not desk.page.is_open and desk.acts == ["show", "send", "close"]


def test_what_somebody_agrees_to_is_an_example_and_the_button_says_so() -> None:
    desk = Desk(about="")
    desk.reads("an example")
    said = " ".join(desk.words)
    assert "The error is made up, and stays here." in said and "One like it goes to Claude Sonnet 5.6 at Anthropic." in said
    assert "It does not know every one." in said
    assert desk.buttons() == ["Read their rules", "Go ahead", "Back"]
    desk.press(desk.page.send)
    assert desk.pressed[-1] == ("go ahead", f"ask_{'a' * 40}") and "send" not in desk.acts
    notice_the_wait(desk.window)
    assert "One moment…" in desk.words and "Sending it…" not in desk.words
    desk.tell("put away")
    assert not desk.page.is_open


@pytest.mark.parametrize(("state", "says"), [
    ("too late", "Its time is over. Nothing was sent."),
    ("no money left", "There is no room for it below your limit."),
    ("nothing to read", "The suggestion is over by now."),
    ("others look on", "Others may see this screen."),
])
def test_what_cannot_be_sent_has_no_button_for_it(state: str, says: str) -> None:
    desk = Desk()
    desk.reads(state)
    assert "Send it once" not in desk.buttons() and says in desk.words
    assert not desk.page.send.isVisible()


def test_the_address_of_the_rules_has_to_prove_whose_it_is(monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    desk = Desk()
    desk.reads()
    rules = desk.page.reading.rules
    desk.press(rules)
    assert opened == [request("shown").rules]
    desk.tell(name="b", rules="http://docs.example/keeps.html")
    assert not rules.isVisible()
    rules.click()
    assert len(opened) == 1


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
        desk.page.show_one()
        desk.window.close()
        desk.tell()
    assert desk.acts == ["show", "close"] and not desk.page.is_open


def test_what_came_of_it_is_told_to_whoever_comes_back() -> None:
    desk = Desk()
    desk.sends()
    desk.window.close()
    pump()
    desk.tell("it went for nothing")
    desk.window.show()
    pump()
    assert "It went, and nothing came of it." in desk.words


@pytest.mark.parametrize(("width", "height"), [(400, 300), (1400, 900)])
def test_it_holds_at_every_size(width: int, height: int) -> None:
    desk = Desk(width, height)
    desk.reads(words=WORDS + "\n" + "x" * 3000 + "\n" + "把分布式系统那一章写完。" * 40)
    assert_nothing_clipped(desk.window)
    page = desk.page
    assert page.send.mapTo(desk.window, QPoint(0, 0)).y() < height, "the buttons are always there"
    assert page.reading.content.width() <= WIDEST
    assert place(page.send, desk.window).right() <= WIDEST - SIDE


def test_a_page_that_was_never_shown_is_no_trouble() -> None:
    page = RequestPage(Store())
    page.show_one()
    page.apply(request("an example"))
    assert page.is_open
    pump()
    assert not page.is_open
