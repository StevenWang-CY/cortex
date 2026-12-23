"""Long words and Chinese words, in every part that takes any, in a window and in a narrow one."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from functools import partial
from typing import get_args

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.arrange import Bar, Column
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button, ButtonKind
from cortex.apps.desktop_shell.ui.field import Field
from cortex.apps.desktop_shell.ui.notice import Notice
from cortex.apps.desktop_shell.ui.places import Places
from cortex.apps.desktop_shell.ui.rows import Entries, Item, Row
from cortex.apps.desktop_shell.ui.state import StateView
from cortex.apps.desktop_shell.ui.stops import Route, Stop, Stops
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.ui.window import AppWindow, FloatingSheet
from cortex.scripts.desktop_scenes import CHINESE, LONG, Scene, board


@dataclass(frozen=True, slots=True)
class Words:
    sentence: str
    does: str
    """What a button does."""
    name: str
    """Of a Mac, a place or a setting."""
    where: str
    label: str
    """Of a field."""
    answers: tuple[str, ...]
    keeps: str
    """The answer that changes nothing."""


ENGLISH = Words(
    LONG, "Save all three and open the documentation beside them", "The MacBook Pro I carry around with me",
    "documentation.of-every-library.example.org", "Relay",
    ("1 an hour", "2 an hour", "4 an hour", "As many as it takes"), "Keep it",
)
HAN = Words(
    f"{CHINESE}，让从没见过防护令牌的读者也能明白为什么需要它，还要补上三张图和一个完整的例子",
    "保存这三个文件，然后在旁边打开它们的说明文档", "办公室里靠窗那台工作站电脑", "实验室的 Mac Studio 上的浏览器",
    "中继", ("每小时一次", "每小时两次", "每小时四次", "需要多少就多少"), "不改了",
)


def scenes() -> Iterator[Scene]:
    for language, words in (("long", ENGLISH), ("Chinese", HAN)):
        for width in (400, 280):
            yield Scene(f"{language} words, {width} wide", partial(_every_part, words, width))
        yield Scene(f"{language} words, a question in a row", partial(_question, words), view=True)
        yield Scene(f"{language} words, sheet", partial(_sheet, words), view=True)


def _beside(*parts: QWidget) -> Bar:
    line = Bar()
    for part in parts:
        line.put(part)
    return line


def _every_part(words: Words, width: int) -> QWidget:
    entries, stops = Entries(), Stops("What it changes")
    entries.set_items([Item("a", words.sentence, words.where), Item("b", words.name, words.sentence, opens=False)])
    stops.set_stops([Stop("a", words.sentence, words.where), Stop("b", words.name, "VS Code", "full")])
    refused = Field("Relay", words.sentence, label=words.label)
    refused.refuse(words.sentence)
    notice = Notice()
    window = board(
        Text(words.sentence, "lead", most=3),
        _beside(*(Button(words.does, kind) for kind in get_args(ButtonKind))),
        _beside(Places([words.name, words.where, words.does], "Places", across=True)),
        Places([words.name, words.sentence], "Settings"),
        notice, StateView(words.sentence, words.sentence, words.does),
        Field("Goal", words.sentence, role="head"), refused, entries, stops,
        Row(words.name, words.sentence, Button(words.does), role="head", marked="you are here"),
        Row(words.name, words.sentence, Switch(True)), Row(words.name, "", Text(words.sentence, "body", "ink_3")),
        Route([words.name, words.sentence], "First steps"),
        width=width,
    )
    notice.tell(words.sentence, words.does)
    layout = window.layout()
    assert layout is not None
    window.set_size((width, layout.heightForWidth(width)))
    return window


def _question(words: Words) -> QWidget:
    """It opens where its button was, under the words it belongs to."""

    window = AppWindow("Gallery", (400, 100))
    column = Column(window, side=24, top=20, bottom=20)
    often = Ask(words.answers[2], words.name, [(text, text) for text in words.answers], words.keeps)
    column.put(Row(words.name, words.sentence, Switch(True)))
    column.put(Row(words.name, "", often))
    column.put(Row(words.name, words.sentence, Switch(False)))
    often.open()
    window.set_size((400, column.heightForWidth(400)))
    return window


def _sheet(words: Words) -> QWidget:
    sheet, stops, bar = FloatingSheet("Suggestion"), Stops("What it changes"), Bar()
    stops.set_stops([Stop("a", words.does, "VS Code"), Stop("b", words.name, words.where)])
    bar.put(Button(words.does, "main"))
    bar.put(Button(words.answers[0]))
    bar.put(Button(words.answers[1]), far=True)
    sheet.column.put(Text(words.sentence, "title"))
    sheet.column.put(stops, 14)
    sheet.column.put(bar, 12)
    sheet.fit()
    return sheet
