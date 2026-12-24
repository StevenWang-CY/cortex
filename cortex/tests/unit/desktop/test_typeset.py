"""Words in lines: as heavy, as high and as long as the design says."""

from __future__ import annotations

import math
import random
import sys
from collections.abc import Callable
from dataclasses import replace

import numpy as np
import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QTextLayout

from cortex.apps.desktop_shell.theme.palette import DAY
from cortex.apps.desktop_shell.theme.typeface import ROLES, Role, face
from cortex.apps.desktop_shell.ui import letters, phrases
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.ui.text import LiveText, Text
from cortex.apps.desktop_shell.ui.typeset import Block, natural_width, typeset
from cortex.tests.support.desktop import (
    assert_nothing_clipped,
    counted,
    picture,
    pixels,
    plain,
    pump,
    shown,
    spoken,
)

GOAL = "finish the failing parser test"
LONG = (
    "Rewrite the section on failure models so that a reader who has never seen a fencing token"
    " understands why it is needed"
)
CHINESE = "把分布式系统那一章写完"


def ink(block: Block, scale: int = 2) -> float:
    """How much of the paper the words cover, in square pixels."""

    image = QImage(int(block.width + 20) * scale, (block.height + 20) * scale, QImage.Format.Format_RGB32)
    image.setDevicePixelRatio(scale)
    image.fill(QColor("white"))
    painter = QPainter(image)
    block.draw(painter, 10, 5, QColor("black"))
    painter.end()
    green = np.frombuffer(image.constBits(), np.uint32) >> 8 & 0xFF
    return float((255 - green).sum()) / 255 / scale**2


# -- weight -----------------------------------------------------------------


def test_letters_have_one_weight_at_every_size() -> None:
    """macOS draws small letters as pictures and makes them a quarter bolder.

    Twice the size is four times the ink, whichever way the size would be drawn.
    """

    small, large = replace(face("title"), size=20, line=24), replace(face("title"), size=40, line=48)
    assert ink(typeset(GOAL, large)) / ink(typeset(GOAL, small)) == pytest.approx(4, rel=0.03)


def test_the_weight_of_a_role_is_the_one_in_the_design() -> None:
    lead = face("lead")
    amounts = [ink(typeset(GOAL, replace(lead, weight=weight))) for weight in (400, lead.weight, 600)]
    assert amounts == sorted(amounts) and amounts[0] < amounts[1] * 0.97


def drawn(shape: QPainterPath, scale: int, *, down: float = 0) -> np.ndarray:
    """How much of each pixel a shape covers, from 0 to 1, with 64 pixels in each direction."""

    image = QImage(64 * scale, 64 * scale, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    with QPainter(image) as painter:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(scale, scale)
        painter.translate(12, 48 + down)
        painter.fillPath(shape, QColor("black"))
    green = np.frombuffer(image.constBits(), np.uint32).reshape(64 * scale, 64 * scale) >> 8 & 0xFF
    return (255 - green.astype(float)) / 255


def of_the_font(text: str) -> list[QPainterPath]:
    """The letters as the font has them, in parts that lie over one another."""

    layout = QTextLayout(text, face("lead").font)
    layout.beginLayout()
    layout.createLine()
    layout.endLayout()
    found = [
        run.rawFont().pathForGlyph(glyph) for run in layout.glyphRuns() for glyph in run.glyphIndexes()
    ]
    for shape in found:
        shape.setFillRule(Qt.FillRule.WindingFill)
    return found


def of_the_app(text: str) -> list[QPainterPath]:
    shapes = [shape for shape, _ in typeset(text, face("lead")).letters]
    return [shape.translated(-shape.boundingRect().left(), 0) for shape in shapes]


def test_where_the_parts_of_a_letter_meet_nothing_is_darker() -> None:
    """The bar and the stem of a "T" end at the same height, here in the middle of a pixel."""

    [bare] = of_the_font("T")
    top = bare.boundingRect().top()
    half = 0.5 - (top - np.floor(top))
    [joined] = of_the_app("T")
    for shape, even in ((bare, False), (joined, True)):
        image = drawn(shape, 1, down=half)
        edge = next(row for row in image if row.max() > 0.2)
        inside = edge[edge > 0.2][1:-1]
        assert (inside.max() - inside.min() < 0.04) == even


@pytest.mark.parametrize("text", ["abcdefghijklm", "nopqrstuvwxyz", "ABCDEFGHIJKLM", "NOPQRSTUVWXYZ", "0123456789", "?!&@#%éüñ"])
def test_a_letter_in_one_piece_is_the_same_letter(text: str) -> None:
    """Drawn eight times as large, no hole is filled and no curve has corners."""

    for bare, joined in zip(of_the_font(text), of_the_app(text), strict=True):
        moved = bare.translated(-bare.boundingRect().left(), 0)
        whole = drawn(joined, 8)
        assert np.abs(drawn(moved, 8) - whole).sum() < 0.01 * whole.sum()


def test_a_letter_is_kept_once_however_often_it_is_written() -> None:
    """While somebody drags the edge of a window, every text is set at every width."""

    lines = [typeset("nine times nine is eighty-one", face("body"), width) for width in range(80, 200)]
    kept = {id(shape) for line in lines for shape, _ in line.letters}
    assert len(kept) == len(set("ninetimeseighty-o"))


def test_letters_nobody_has_written_for_long_are_forgotten(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(letters, "_MOST", 10)
    monkeypatch.setattr(letters, "_known", {})
    lines = [typeset(line, face("body")) for line in ("a goal nobody had", "with other letters", "42")]
    assert 0 < len(letters._known) <= 10 and all(line.letters for line in lines)


# -- lines ------------------------------------------------------------------


def test_lines_stand_where_a_browser_puts_them() -> None:
    """The font of the voice is higher than its lines; Chrome lets it reach over them."""

    if sys.platform == "darwin":
        assert {name: role.baseline for name, role in ROLES.items()} == {
            "lead": 30, "title": 23, "head": 19, "row": 16, "label": 14, "hour": 13,
            "body": 14, "small": 13, "press": 13,
        }
    block = typeset(GOAL, face("lead"), 250)
    assert len(block.lines) == 2 and block.height == 2 * face("lead").line


def test_a_headline_has_even_lines() -> None:
    block = typeset("The same error, nine times in ten minutes.", face("title"), 336, even=True)
    assert block.lines == ("The same error, nine", "times in ten minutes.")
    greedy = typeset("The same error, nine times in ten minutes.", face("title"), 336)
    assert len(greedy.lines) == len(block.lines), "evening out must not cost a line"


def test_no_word_stands_alone_on_the_last_line() -> None:
    text = "You have used it since, so Cortex left it alone. It is yours now."
    for width in range(180, 420, 7):
        lines = typeset(text, face("body"), width).lines
        assert len(lines) == 1 or " " in lines[-1], (width, lines)
        assert " ".join(lines) == text


@pytest.mark.parametrize("text", [
    "在另一台电脑上继续写第三章的开头部分。", "把论文的第三章写完，然后给老师发一封邮件",
    "用户登录之后页面没有刷新，需要检查令牌的有效期", "明日の会議の前に、資料を読み返しておく。",
])
def test_no_letter_stands_alone_on_the_last_line_in_chinese_and_japanese(text: str) -> None:
    for width in range(70, 420, 3):
        lines = typeset(text, face("body"), width).lines
        assert "".join(lines) == text
        assert len(lines) == 1 or sum(letter.isalnum() for letter in lines[-1]) > 1, (width, lines)
        assert not any(line[0] in "。，、" for line in lines), (width, lines)


def as_full_as_can_be(text: str, width: int) -> list[str]:
    lines = [""]
    for word in text.split():
        longer = f"{lines[-1]} {word}".strip()
        if natural_width(longer, face("body")) <= width:
            lines[-1] = longer
        else:
            lines.append(word)
    return lines


def test_a_paragraph_uses_the_width_it_has() -> None:
    """Even lines are for a headline. Here only the last two give way, for the last word, or all
    of them where the last one would hang alone."""

    seen = set()
    for width in range(180, 420, 24):
        full = as_full_as_can_be(LONG, width)
        long = [natural_width(line, face("body")) for line in full]
        hangs = 3 * long[-1] < max(long)
        seen.add(hangs)
        lines = typeset(LONG, face("body"), width).lines
        assert len(lines) == len(full) and (hangs or [*lines[:-2]] == full[:-2]), lines
    assert seen == {False, True}


def test_a_word_longer_than_the_line_is_broken() -> None:
    block = typeset("a-very-long-subdomain.documentation.example.org", face("small"), 100)
    assert len(block.lines) > 1 and max(block.ends) <= 100


def test_words_keep_the_margins_of_their_label() -> None:
    text = Text(LONG)
    text.setContentsMargins(30, 4, 30, 4)
    window = shown(text)
    assert max(text.block.ends) <= text.width() - 60
    assert text.height() == text.block.height + text.block.tail + 8
    assert_nothing_clipped(window)


def test_what_does_not_fit_ends_in_three_dots() -> None:
    row = typeset("Time, Clocks, and the Ordering of Events", face("row"), 200, most=1)
    assert row.cut and row.lines[0].endswith("…") and row.width <= 200
    lead = typeset(LONG, face("lead"), 352, most=3)
    assert lead.cut and len(lead.lines) == 3
    assert LONG.startswith(" ".join(lead.lines).rstrip("…")) and max(lead.ends) <= 352
    assert " ".join(lead.lines).rstrip("…") + " " in LONG, "a headline is cut between two words"
    assert not typeset(GOAL, face("lead"), 352, most=3).cut


@pytest.mark.parametrize("words", [LONG, CHINESE * 3, f"写完 {LONG}", "🎉 " * 30], ids=["Latin", "Chinese", "mixed", "emoji"])
@pytest.mark.parametrize("role", ["head", "row", "small"])
def test_a_line_that_was_cut_uses_the_room_there_is(words: str, role: Role) -> None:
    """One more letter would not have found room, whatever script it is in."""

    set_in = face(role)
    for width in range(120, 340, 13):
        cut = typeset(words, set_in, width, most=1)
        [line] = cut.lines
        kept = line.removesuffix("…")
        assert cut.cut and words.startswith(kept) and cut.width <= width
        more = words[: len(kept) + 1].rstrip()
        if more != kept:
            assert natural_width(f"{more}…", set_in) > width - 1, f"{kept!r} at {width}"


@pytest.mark.parametrize("letter", ["e\u0301", "🎉", "👩‍👩‍👧", "नि"], ids=["accent", "emoji", "family", "Hindi"])
def test_a_line_is_never_cut_inside_a_letter(letter: str) -> None:
    """What a person takes for one letter may be several to a computer."""

    for width in range(40, 220, 7):
        [line] = typeset(letter * 40, face("row"), width, most=1).lines
        kept = line.removesuffix("…")
        assert kept == letter * (len(kept) // len(letter)), f"{kept!r} at {width}"


LETTERS = [
    *"把分布式系统那一章写完，让见过。、《》（）「」ーコルテックスは今日の仕事を続けます", *"abc fi fl ffi ()[]“”‘’!?:;.,-—…  ",
    "\n", "\u00a0", "\u200d", "\ufeff", "🎉", "👩‍👩‍👧", "e\u0301", "नि", "한국어", "العربية", "ไทย", "𠮷",
]
"""What may stand in the title of a web page."""


@pytest.mark.parametrize("seed", range(8))
def test_whatever_somebody_writes_nothing_is_lost(seed: int) -> None:
    chance = random.Random(seed)
    for _ in range(60):
        text = "".join(chance.choices(LETTERS, k=chance.randrange(1, 40)))
        width, most = chance.randrange(30, 420), chance.choice([0, 1, 2, 3])
        role: Role = chance.choice(["lead", "title", "row", "small"])
        block = typeset(text, face(role), width, most=most, even=role in ("lead", "title"))
        shown_there, whole = ("".join(one.replace("\ufeff", "").split()) for one in ("".join(block.lines), text))
        assert not most or len(block.lines) <= most
        if block.cut:
            assert shown_there.endswith("…") and whole.startswith(shown_there[:-1]), repr(text)
        else:
            assert shown_there == whole, repr(text)


@pytest.mark.parametrize("role", ["lead", "row"])
def test_half_an_emoji_is_left_out(role: Role) -> None:
    """Some programs cut a title after so many units, whatever stands there."""

    half = "写完 \ud83c"
    assert typeset(f"{half} it", face(role), 300, even=role == "lead").lines == ("写完  it",)
    text = Text(half, role)
    assert_nothing_clipped(shown(text))
    field = Field("Goal", half, role="head")
    shown(field)
    field.line.setFocus()
    assert picture(field.line).width() > 0


def test_what_fits_without_its_line_breaks_is_not_cut() -> None:
    title = typeset("One\ntwo", face("row"), 200, most=1)
    assert title.lines == ("One two",) and not title.cut
    assert typeset("One\ntwo", face("row"), 30, most=1).cut


@pytest.mark.parametrize("text", [
    "It draws your day as one line, across every Mac you work on. When you go round in circles it says so"
    " once, offers a step, and takes it back if you like.",
    "Cortex has stopped. Nothing can connect until it runs.",
    "From which program and page is in front, and for how long. Never which keys, and never what you write.",
])
def test_no_line_hangs_alone(text: str) -> None:
    """At any width the last line is a third of the longest, at least, and nothing gets higher for it."""

    body = face("body")
    for width in range(180, 440, 7):
        block = typeset(text, body, width)
        assert max(block.ends) <= width
        if len(block.lines) > 1:
            assert block.ends[-1] >= max(block.ends) / 3 - 1, block.lines
        assert " ".join(block.lines) == text


@pytest.mark.parametrize("sentences", [
    ("Chrome isn’t connected.", "As soon as it is, this is taken back."),
    ("The same error for eight minutes.", "One tab opened, one file shown. You kept it."),
    ("VS Code could not find parser.py.", "The tab stays, because you have used it since."),
    ("“Is it there?”", "Nobody can tell."), ("把第三章写完了。", "然后给老师发一封邮件。"),
])
def test_of_two_lines_the_first_ends_with_its_sentence(sentences: tuple[str, str]) -> None:
    """Nobody has to read on with a single word at the end of it: "Chrome isn’t connected. As"."""

    body, between = face("body"), " " if sentences[0].isascii() or sentences[0][0] < "\u3000" else ""
    text, room = between.join(sentences), max(natural_width(one, body) for one in sentences) + 1
    whole = natural_width(text, body)
    assert room < whole
    for width in range(math.ceil(room), math.ceil(whole), 5):
        assert typeset(text, body, width).lines == sentences, width


@pytest.mark.parametrize("role", ["body", "row"])
def test_keys_that_are_pressed_together_stay_together(role: Role) -> None:
    text = "Set up. Open VS Code, or if it is open, press Shift-Command-P there and choose “Reload Window”."
    for width in range(130, 420, 7):
        block = typeset(text, face(role), width)
        assert [line for line in block.lines if "Shift-" in line and "Shift-Command-P" not in line] == []
        assert " ".join(block.lines) == text
    assert typeset(text, face(role), 40).width <= 44, "unless there is no room for them at all"


def test_a_sentence_that_is_too_short_for_a_line_does_not_get_one() -> None:
    text = "Done. One tab opened, one file shown, and nothing else has changed."
    for width in range(240, 420, 9):
        assert typeset(text, face("body"), width).lines[0] != "Done."


@pytest.mark.parametrize("role", ["lead", "title"])
def test_large_letters_begin_on_the_edge_whatever_letter_it_is(role: Role) -> None:
    """In every line. The room before an "F" is four pixels of a headline, and before a "T" one."""

    for words in ("Fix the line", "Tell the others", "Working since 9:02.", "把分布式系统那一章写完", "“A title”"):
        block = typeset(f"{words} {words}", face(role), 150)
        assert len(block.lines) > 1
        lefts: dict[float, float] = {}
        for shape, at in block.letters:
            left = shape.boundingRect().left() + at.x()
            lefts[at.y()] = min(left, lefts.get(at.y(), left))
        assert list(lefts.values()) == [pytest.approx(0, abs=0.01)] * len(block.lines), words


def test_small_letters_stay_where_the_font_puts_them() -> None:
    assert typeset("Fix the line", face("body")).pulled == 0


def test_line_breaks_in_a_text_count() -> None:
    assert typeset("one\ntwo\r\nthree", face("body"), 300).lines == ("one", "two", "three")


# -- other scripts ----------------------------------------------------------


@pytest.mark.skipif(sys.platform != "darwin", reason="the Chinese face is the Mac's")
def test_chinese_is_as_heavy_as_the_voice_and_a_little_smaller() -> None:
    lead = face("lead")
    assert natural_width(CHINESE, lead) == pytest.approx(len(CHINESE) * round(lead.size * 0.92), abs=1)
    beside = ink(typeset(CHINESE, lead)) / natural_width(CHINESE, lead)
    voice = ink(typeset(GOAL, lead)) / natural_width(GOAL, lead)
    assert beside < voice * 2.2, "drawn in a bold face"


SENTENCE = "把分布式系统那一章写完，让从没见过防护令牌的读者也能明白为什么需要它"


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS knows the words")
@pytest.mark.parametrize("role", ["lead", "title"])
@pytest.mark.parametrize("before", ["", "🎉🎉"], ids=["words", "after emoji"])
def test_a_large_chinese_line_ends_between_two_words(role: Role, before: str) -> None:
    """There is no space to show where. A title that ends inside a word is read twice."""

    for width in range(150, 420, 9):
        lines = typeset(before + SENTENCE, face(role), width, even=True).lines
        assert "".join(lines) == before + SENTENCE
        for word in ("系统", "防护", "令牌", "读者", "明白", "为什么", "需要"):
            assert any(word in line for line in lines), f"{word} is torn at {width}: {lines}"
        assert not any(line.startswith("，") for line in lines)


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS knows the words")
def test_holding_words_together_changes_nothing_else() -> None:
    lead = face("lead")
    for text in (SENTENCE, "写完 chapter two 的初稿", "🎉 把《时间、时钟》读完", "把 first office 写完，fluffy", GOAL):
        plain_one, held = typeset(text, lead), typeset(text, lead, even=True)
        assert held.lines == plain_one.lines == (text,)
        assert held.width == pytest.approx(plain_one.width, abs=0.1)
        assert len(held.letters) == len(plain_one.letters)
    cut = typeset(SENTENCE, lead, 200, most=2, even=True)
    assert cut.cut and SENTENCE.startswith("".join(cut.lines).rstrip("…"))
    narrow = typeset(SENTENCE, lead, 40, even=True)
    assert "".join(narrow.lines) == SENTENCE and max(narrow.ends) <= 40, "where no word fits, letters have to do"


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS knows the words")
def test_a_word_of_two_scripts_is_one_word() -> None:
    words = "周末去商场买一件T恤和一双新鞋"
    assert f"T{phrases.JOINER}恤" in phrases.held_together(words)
    for width in range(120, 320, 7):
        lines = typeset(words, face("lead"), width, even=True).lines
        assert "".join(lines) == words and any("T恤" in line for line in lines), lines


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS knows the words")
def test_what_opens_stays_with_what_follows() -> None:
    title = "把《时间、时钟》读完"
    for width in range(130, 300, 7):
        lines = typeset(title, face("lead"), width, even=True).lines
        assert "".join(lines) == title and not any(line.endswith("《") for line in lines)
        assert not any(line.startswith(("、", "》")) for line in lines), "nor does a line begin with these"
        assert all(any(word in line for line in lines) for word in ("时间", "时钟")), lines


def test_where_nobody_knows_the_words_a_headline_stays_as_it_is(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "Foundation", None)
    monkeypatch.setattr(phrases, "_foundation", phrases._foundation.__wrapped__)
    assert phrases.held_together.__wrapped__(SENTENCE) == SENTENCE


def test_an_emoji_does_not_shift_what_comes_after_it() -> None:
    """For Qt it is two letters, for Python one."""

    row = face("row")
    apart = typeset("🎉", row).width + typeset(CHINESE, row).width
    assert typeset(f"🎉{CHINESE}", row).width == pytest.approx(apart, abs=0.5)


def test_an_emoji_does_not_disappear() -> None:
    """It has no outline. It also takes two places in the text, not one."""

    plain, block = typeset("finish  now", face("row")), typeset("finish 🎉 now", face("row"))
    assert block.width > plain.width
    if sys.platform == "darwin":
        assert ink(block) > ink(plain) * 1.2
    cut = typeset("🎉 finish 🎉 the 🎉 paper", face("row"), 90, most=1)
    assert cut.cut and "�" not in cut.lines[0]
    mixed = typeset(f"🎉 {CHINESE} 🎉", face("row"), 90)
    assert "".join(mixed.lines).replace(" ", "") == f"🎉{CHINESE}🎉"


# -- as a part --------------------------------------------------------------


def test_letters_that_hang_below_the_line_are_drawn_whole() -> None:
    """A line of the lead is lower than its letters, and a widget cuts off what reaches out."""

    text = Text("Nothing yet, joggling", "lead")
    window = shown(text, Text("under it"))
    assert_nothing_clipped(window)
    lowest = max(point.y() for point in pixels(picture(text), DAY.ink))
    assert lowest > face("lead").line, "the tails are not there"
    under = window.findChildren(Text)[1]
    assert under.y() == text.y() + face("lead").line + 16, "they pushed the next line away"


def test_a_text_is_as_high_as_its_words_at_every_width() -> None:
    text = Text(LONG, "title")
    window = shown(text)
    for width in (300, 500, 420):
        window.resize(width, window.layout().heightForWidth(width))
        pump()
        assert_nothing_clipped(window)
        assert text.height() == text.block.height + text.block.tail


def test_what_looks_like_html_is_read_out_as_it_stands() -> None:
    assert spoken(Text("the <title> of a page & <b>more</b>")) == "the <title> of a page & <b>more</b>"


def test_a_cut_text_can_be_read_in_full_under_the_pointer() -> None:
    text = Text(LONG, "row", most=1)
    window = shown(text)
    assert text.block.cut and plain(text.toolTip()) == LONG
    assert spoken(text) == LONG
    window.resize(1400, 80)
    pump()
    assert not text.block.cut and text.toolTip() == ""
    window.resize(400, 80)
    pump()
    for words, whole in (("Short", ""), (LONG, LONG)):
        text.setText(words)
        assert plain(text.toolTip()) == whole, "also when only the words change"


def test_the_same_again_draws_nothing() -> None:
    note = LiveText("2:14 left", "row")
    shown(note)
    with counted() as count:
        assert not note.tell("2:14 left")
        pump()
        assert count.paints == 0
        assert note.tell("2:13 left", "two minutes thirteen left")
        pump()
        assert count.paints > 0
    assert spoken(note) == "two minutes thirteen left"


@pytest.mark.parametrize("kind", [Text, LiveText, Button])
def test_what_has_no_words_takes_no_room_and_leaves_no_gap(kind: Callable[[str], Text | Button]) -> None:
    above, part, below = Text("above"), kind(""), Text("below")
    shown(above, part, below)
    empty = below.y()
    assert not part.isVisible() and empty == above.y() + face("body").line + 16
    part.setText("One moment")
    pump()
    assert part.isVisible() and below.y() == empty + part.heightForWidth(part.width()) + 16
    part.setText("")
    pump()
    assert not part.isVisible() and below.y() == empty


@pytest.mark.parametrize("kind", [Text, LiveText, Button])
def test_what_a_view_has_hidden_stays_hidden_when_its_words_change(kind: Callable[[str], Text | Button]) -> None:
    part = kind("4 an hour")
    shown(part)
    part.hide()
    part.setText("2 an hour")
    pump()
    assert not part.isVisible()


def test_telling_a_note_before_it_has_a_place_opens_no_window() -> None:
    note = LiveText("")
    note.tell("One moment")
    assert not note.isVisible()
    shown(note)
    assert note.isVisible() and not note.isWindow()


def test_a_total_stands_at_the_right_edge() -> None:
    text = Text("5 h 38", "row")
    text.setAlignment(Qt.AlignmentFlag.AlignRight)
    shown(text)
    columns = [point.x() for point in pixels(picture(text), DAY.ink)]
    assert min(columns) > text.width() / 2 and QRectF(text.rect()).right() - max(columns) < 4
