"""The view of one request: choosing what may go, every word of it, and what came back."""

from __future__ import annotations

import json
import time
from typing import Any

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.views.claude import request as request_module
from cortex.apps.desktop_shell.views.claude.asking import Asking
from cortex.apps.desktop_shell.views.claude.request import RequestView
from cortex.scripts.desktop_scenes import LONG
from cortex.scripts.desktop_scenes.claude import PHRASE, WORDS, answer, preview
from cortex.tests.support.desktop import (
    assert_nothing_clipped,
    chain,
    picture,
    place,
    pump,
    spoken,
    until,
)
from cortex.tests.unit.desktop.request_desk import LEFT, Desk, anew

# -- choosing ---------------------------------------------------------------


def test_nothing_goes_along_until_somebody_chooses_it_and_that_is_remembered() -> None:
    desk = Desk(chosen=())
    desk.view.begin()
    pump()
    assert desk.said == [] and desk.view.is_open and "Nothing goes yet." in desk.words
    assert not desk.view.acts.show_it.isEnabled()
    desk.view.choosing.switches["noticed"].click()
    assert json.loads(desk.kept["may_go_to_claude"]) == ["noticed"]
    desk.press(desk.view.acts.show_it)
    [(_, letter)] = desk.said
    assert [name for name, on in letter["selection"].items() if on] == ["noticed"]
    assert Desk(chosen=json.loads(desk.kept["may_go_to_claude"])).view.choosing.choice.kinds == {"noticed"}


@pytest.mark.parametrize("kept", ["", "{", "3", '["something older"]', '{"noticed": true}', None])
def test_what_cannot_be_read_was_not_chosen(kept: Any) -> None:
    view = RequestView({"may_go_to_claude": kept})
    assert view.choosing.choice.is_empty or view.choosing.choice.kinds == {"noticed"} and "noticed" in str(kept)


def test_a_note_goes_with_one_request_and_is_kept_nowhere() -> None:
    desk = Desk(chosen=())
    desk.view.begin()
    desk.view.choosing.note.line.setFocus()
    QTest.keyClicks(desk.view.choosing.note.line, "why here?")
    desk.press(desk.view.acts.show_it)
    assert desk.said[0][1]["extra_context"] == "why here?" and "why here?" not in str(desk.kept)
    made = preview(kinds=())
    made["selection"]["extra_context"] = True
    desk.view.apply_preview(made)
    desk.later += Asking.UNREAD_MS
    desk.press(desk.view.acts.back)
    assert desk.view.choosing.note.text == "why here?", "nothing has gone yet"
    desk.press(desk.view.acts.show_it)
    desk.view.apply_preview(made)
    desk.later += Asking.UNREAD_MS
    desk.press(desk.view.acts.send)
    desk.view.apply_confirmation(answer())
    desk.press(desk.view.acts.back)
    note = desk.view.choosing.note
    assert note.text == "" and not desk.view.is_open
    desk.view.choosing.switches["noticed"].click()
    note.line.setText("some")
    QTest.keyClick(note.line, Qt.Key.Key_Escape)
    assert note.text == "", "nor does Escape bring it back"


def test_the_note_takes_no_more_than_goes() -> None:
    """Whoever writes on would think that all of it goes."""

    desk = Desk()
    desk.view.choosing.note.line.insert("x" * 5_000)
    assert desk.view.choosing.note.text == desk.view.choosing.choice.words == "x" * 2_000


def test_the_buttons_stay_where_they_are_from_page_to_page() -> None:
    """Whoever goes to and fro between choosing and reading finds them in the same place."""

    desk, places, edges = Desk(), set(), []
    for button in (None, desk.view.acts.back):
        desk.reads() if button is None else desk.press(button)
        places.add(place(desk.view.acts, desk.window).getRect())
        [edge] = [page for page, line in desk.view.acts._edges.items() if line.isVisible()]
        edges.append(edge)
    assert len(places) == 1 and edges == [desk.view.reading, desk.view.choosing], "with the line over them"


def test_while_it_is_prepared_the_button_says_so_and_asks_for_no_other() -> None:
    desk = Desk()
    desk.reads()
    desk.press(desk.view.acts.back)
    desk.press(desk.view.acts.show_it)
    assert "One moment…" in desk.words and desk.view.acts.show_it.busy
    desk.press(desk.view.acts.show_it)
    assert desk.deeds == ["prepare", "give back", "prepare"]
    desk.view.apply_preview(preview(name="b"))
    pump()
    assert "One moment…" not in desk.words and not desk.view.acts.show_it.busy


# -- reading ----------------------------------------------------------------


def test_every_word_that_would_go_can_be_read() -> None:
    long = "\n".join([WORDS, *(f"    x_{n} = compute({n})" for n in range(120))])
    desk = Desk()
    desk.reads(preview(long))
    seen = " ".join(desk.words)
    for line in long.split("\n"):
        assert line.strip() in seen, line
    assert_nothing_clipped(desk.window)


def test_under_the_words_stands_what_became_of_each_kind_and_who_keeps_them_how_long() -> None:
    desk = Desk()
    desk.reads()
    said = desk.words
    chose, keep = said.index("What you chose"), said.index("How long they keep it")
    [last] = [at for at, words in enumerate(said) if "</CONTEXT>" in words]
    assert last < chose < keep, "in this order down the page"
    assert said[chose + 1 : chose + 3] == ["What Cortex noticed", "goes"]
    assert "goes, and one secret was taken out" in said[chose:keep] and "Your note" not in said
    assert "Anthropic deletes what it gets and what Claude answers within 30 days." in said[keep + 1]


def test_a_new_request_begins_at_its_beginning() -> None:
    desk = Desk()
    desk.reads()
    bar = desk.view.reading.verticalScrollBar()
    for payload in (preview(name="b"), None):
        bar.setValue(bar.maximum())
        assert bar.value() > 0
        if payload is not None:
            desk.reads(payload)
        else:
            desk.press(desk.view.acts.send)
            bar.setValue(bar.maximum())
            desk.view.apply_error({"operation": "confirm", "message": "refusal"})
            pump()
        assert bar.value() == 0


def test_the_words_stand_between_two_lines_of_their_own() -> None:
    desk = Desk()
    desk.reads()
    quoted = desk.view.reading.words.quoted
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
    desk.reads(preview(long))
    assert time.monotonic() - began < 5
    assert "\n".join(piece.text() for piece in desk.view.reading.words.quoted.pieces) == long
    whole = desk.view.reading.words.quoted
    assert whole.height() >= 17 * len(lines), "no line is without its height"
    bar = desk.view.reading.verticalScrollBar()
    bar.setValue(bar.maximum())
    pump()
    last = place(whole.pieces[-1], desk.window)
    assert last.bottom() < place(desk.view.acts, desk.window).top(), "the last line comes into sight"


def test_every_line_keeps_its_place_and_its_spaces() -> None:
    """In code an indent is a word."""

    desk = Desk()
    desk.reads(preview("if a:\n    b()\n\n\n        c()\n" + "\n".join("x" * n for n in range(1, 30))))
    pieces = desk.view.reading.words.quoted.pieces
    assert "\n".join(piece.text() for piece in pieces).startswith("if a:\n    b()\n\n\n        c()\n")
    lefts = [shape.boundingRect().translated(at).left() for shape, at in pieces[0].block.letters]
    assert min(lefts) < 2 and pieces[0].block.height == 16 * 17


def test_the_buttons_say_what_each_does_and_there_is_one_main_one() -> None:
    desk = Desk()
    desk.reads()
    assert desk.buttons() == ["Read their rules", "Send it once", "Change what goes"]
    desk.press(desk.view.acts.send)
    assert desk.said[-1] == ("send", preview()["preview_id"], PHRASE)
    assert desk.buttons() == ["Read their rules", "Send it once"] and desk.view.acts.send.busy
    assert "Sending it…" in desk.words and "Change what goes" in desk.words
    desk.view.apply_confirmation(answer())
    pump()
    assert desk.words[:4] == [
        "Claude has answered.", "This is what came back. Nothing on this Mac was changed by it.",
        "HEADER did not match this line.",
        "re.match returns None when nothing matches, so look at found before you ask it for a group.",
    ]
    assert desk.buttons() == ["Open it", "Done"]
    desk.press(desk.view.acts.back)
    assert not desk.view.is_open and desk.deeds == ["prepare", "send"]


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    found: list[str] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: found.append(url.toString()))
    return found


def test_the_address_of_the_rules_has_to_prove_whose_it_is(opened: list[str]) -> None:
    desk = Desk()
    desk.reads()
    desk.press(desk.view.reading.words.rules)
    assert opened == [preview()["retention"]["documentation_url"]]
    unsafe = preview(name="b")
    unsafe["retention"]["documentation_url"] = "http://docs.example/keeps.html"
    desk.reads(unsafe)
    assert not desk.view.reading.words.rules.isVisible()
    desk.view.reading.words.rules.click()
    assert len(opened) == 1


def test_the_page_that_claude_names_can_be_opened_and_the_answer_stays(opened: list[str]) -> None:
    desk = Desk()
    desk.sends()
    desk.view.apply_confirmation(answer())
    pump()
    said = desk.words
    assert said.index("docs.python.org") == said.index("re.match in the Python docs") + 1, "by its real name"
    [there] = [part for part in chain(desk.window) if spoken(part) == "re.match in the Python docs, Open it"]
    QTest.mouseClick(there, LEFT)
    assert opened == ["https://docs.python.org/3/library/re.html#re.match"]
    assert "Claude has answered." in desk.words


def test_the_step_that_claude_suggests_is_there_to_its_last_word() -> None:
    desk = Desk(400, 500)
    desk.sends()
    desk.view.apply_confirmation(answer(label=LONG))
    pump()
    assert LONG in " ".join(desk.words)
    assert_nothing_clipped(desk.window)


def test_an_address_that_proves_nothing_cannot_be_opened(opened: list[str]) -> None:
    desk = Desk()
    desk.sends()
    unsafe = answer()
    unsafe["plan"]["suggested_actions"][0]["target"] = "https://docs.python.org@evil.example/"
    desk.view.apply_confirmation(unsafe)
    pump()
    assert "re.match in the Python docs" in desk.words and "docs.python.org" not in " ".join(desk.words)
    assert desk.buttons() == ["Done"] and opened == []


# -- the same request anew --------------------------------------------------


def test_whoever_reads_the_same_words_a_second_time_is_told_so() -> None:
    desk = anew(WORDS)
    assert "The same words as before." in desk.words
    assert {piece._ink for piece in desk.view.reading.words.quoted.pieces} == {"ink"}
    desk.press(desk.view.acts.send)
    assert desk.deeds[-1] == "send"


def test_of_other_words_what_is_new_stands_out_to_see_and_to_hear() -> None:
    desk = anew(WORDS.replace("eight minutes", "nine minutes"))
    assert "One line is new and stands out." in desk.words
    pieces = desk.view.reading.words.quoted.pieces
    [new] = [piece for piece in pieces if piece._ink == "ink"]
    assert new.text() == "The same error for nine minutes."
    assert new.accessibleName() == "New: The same error for nine minutes."
    known = [piece for piece in pieces if piece is not new]
    assert {piece._ink for piece in known} == {"ink_3"} and not any(piece.accessibleName() for piece in known)
    assert "\n".join(piece.text() for piece in pieces) == WORDS.replace("eight minutes", "nine minutes")


def test_somebody_who_has_changed_what_goes_reads_all_of_it() -> None:
    desk = Desk()
    desk.reads()
    desk.press(desk.view.acts.back)
    desk.press(desk.view.acts.show_it)
    desk.view.apply_preview(preview(name="b"))
    pump()
    assert "The same words as before." not in desk.words


# -- coming and going -------------------------------------------------------


@pytest.mark.parametrize("reading", [True, False])
def test_nobody_can_send_what_nobody_sees(reading: bool) -> None:
    """Whether the window was closed before the request came or after."""

    desk = Desk()
    if reading:
        desk.reads()
        desk.window.close()
    else:
        desk.view.begin()
        desk.window.close()
        desk.view.apply_preview(preview())
    pump()
    assert desk.deeds == ["prepare", "give back"] and desk.phase == "choosing"


def test_what_was_sent_is_told_to_whoever_comes_back() -> None:
    desk = Desk()
    desk.sends()
    desk.window.close()
    pump()
    desk.view.apply_confirmation(answer())
    desk.window.show()
    pump()
    assert "Claude has answered." in desk.words


def test_the_next_question_waits_until_the_last_answer_has_been_put_down(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whoever carries them drops one that comes too early."""

    monkeypatch.setattr(request_module, "_APART_MS", 40)
    desk = Desk()
    desk.view.begin()
    desk.view.close_request()
    desk.view.choosing.switches["editor_content"].click()
    desk.view.begin()
    assert desk.deeds == ["prepare"]
    began = time.monotonic()
    desk.view._preparing.end()
    desk.view.apply_preview(preview())
    assert desk.deeds == ["prepare", "give back"]
    assert desk.view._preparing.on, "the next one gets all of its time"
    until(lambda: desk.deeds.count("prepare") == 2)
    assert time.monotonic() - began >= 0.03


def test_an_error_about_something_else_changes_nothing() -> None:
    desk = Desk()
    desk.reads()
    for operation in ("status", "cancel", "preview"):
        desk.view.apply_error({"operation": operation, "message": "The local privacy service did not answer in time."})
    assert desk.phase == "reading"


@pytest.mark.parametrize(("went", "said"), [
    (True, "It went, and nothing came of it."), (False, "It did not go."),
    (None, "Cortex can’t tell if it went."),
])
def test_whether_it_went_comes_from_cortex(went: bool | None, said: str) -> None:
    desk = Desk()
    desk.sends()
    desk.view.apply_error({"operation": "confirm", "message": "out_of_time"} | ({} if went is None else {"went": went}))
    pump()
    assert said in desk.words


@pytest.mark.parametrize(("width", "height"), [(400, 300), (1400, 900)])
def test_it_holds_at_every_size(width: int, height: int) -> None:
    desk = Desk(width, height)
    desk.reads(preview(WORDS + "\n" + "x" * 3000 + "\n" + "把分布式系统那一章写完。" * 40))
    assert_nothing_clipped(desk.window)
    acts = desk.view.acts
    assert acts.send.mapTo(desk.window, QPoint(0, 0)).y() < height, "the buttons are always there"
    assert acts.width() <= 640 and desk.view.reading.content.width() <= 640
    desk.press(acts.back)
    assert_nothing_clipped(desk.window)


def test_a_view_that_was_never_shown_is_no_trouble() -> None:
    view = RequestView({"may_go_to_claude": '["noticed"]'})
    view.begin()
    view.apply_preview(preview(kinds=("noticed",)))
    assert view.is_open
    pump()
    assert not view.is_open
    assert isinstance(view, QWidget)


def test_the_page_is_read_before_the_buttons_under_it() -> None:
    desk = Desk()
    desk.reads()
    assert desk.words.index("This is what Claude would get.") < desk.words.index("Send it once")
    desk.press(desk.view.acts.back)
    assert desk.words.index("Nothing goes yet.") < desk.words.index("Show me the request")
