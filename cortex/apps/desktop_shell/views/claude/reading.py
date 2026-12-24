"""What there is to read: the words that would go, and then what came of them."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import BLOCK, HAIR, SECTION, SNUG
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.quoted import Quoted
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.views.claude.along import Along
from cortex.apps.desktop_shell.views.claude.anew import THE_SAME, compare
from cortex.apps.desktop_shell.views.settings.leaf import Leaf, Paragraph
from cortex.libs.schemas.views import ReplyView, RequestView
from cortex.services.presentation.request import proves_whose_it_is


class Reading(Leaf):
    """One request, and in its place what came of it."""

    def __init__(self, keep: Callable[[Mapping[str, bool]], None]) -> None:
        super().__init__()
        self.along = Along(keep)
        self.words = Words()
        self.reply = Reply()
        self.add(self.along, BLOCK)
        self.add(self.words, BLOCK)
        self.add(self.reply)

    def show_view(self, view: RequestView, known: str) -> None:
        """``known``: the words that somebody has read before these."""

        self.first_line.tell(view.title)
        self.about.setText(view.text)
        there = {
            self.along: view.phase in ("shown", "over") and bool(view.words),
            self.words: bool(view.words), self.reply: view.reply is not None,
        }  # fmt: skip
        if view.words:
            self.along.tell(view.along, view.kinds)
            self.words.show_words(view, known)
        if view.reply is not None:
            self.reply.show_reply(view.reply)
        for part, shown in there.items():
            self.have(part, shown)

    def to_the_top(self) -> None:
        self.verticalScrollBar().setValue(0)


class Words(QWidget):
    """The words, and who would keep them how long."""

    def __init__(self) -> None:
        super().__init__()
        self._shown: tuple[str, str, bool] = "", "", False
        self.news = Paragraph()
        self.quoted = Quoted()
        whole = Group("The request, word for word")
        Column(whole).put(self.quoted)
        self._keeps = Paragraph()
        self._at = ""
        self.rules = Button("Read their rules")
        self.rules.clicked.connect(lambda: _open(self._at))
        link = Bar()
        link.put(self.rules)
        column = Column(self)
        column.put(self.news)
        column.put(whole, SNUG)
        column.put(Text("How long they keep it", "head"), SECTION)
        column.put(self._keeps, HAIR)
        column.put(link, HAIR)

    def show_words(self, view: RequestView, known: str) -> None:
        """``known``: what somebody has read here before these. What they have read of the same
        another time only Cortex knows."""

        self._keeps.setText(view.keeps)
        self._at = view.rules if proves_whose_it_is(view.rules) else ""
        present(self.rules, bool(self._at))
        if (view.words, known, view.same) == self._shown:
            return
        self._shown = view.words, known, view.same
        anew = compare(known, view.words) if known else None
        self.news.setText(anew.line if anew is not None else THE_SAME if view.same else "")
        self.quoted.quote(view.words, anew.new if anew is not None and anew.new else None)


class Reply(QWidget):
    """A suggestion in Claude's words. A page that it names stands there by its real name, and
    can be opened."""

    def __init__(self) -> None:
        super().__init__()
        self._headline = Text("", "title")
        self._summary = Paragraph()
        self._step = _Rows()
        column = Column(self)
        column.put(self._headline)
        column.put(self._summary, 7)
        column.put(self._step, SNUG)

    def show_reply(self, reply: ReplyView) -> None:
        self._headline.setText(reply.headline)
        self._summary.setText(reply.summary)
        there = Button("Open it") if proves_whose_it_is(reply.address) else None
        if there is not None:
            there.clicked.connect(lambda: _open(reply.address))
        self._step.show_rows([Row(reply.step, reply.where, there)] if reply.step else [])


class _Rows(QWidget):
    """Rows that are made anew for each answer."""

    def __init__(self) -> None:
        super().__init__()
        self._column = Column(self)
        self._rows: Sequence[Row] = ()

    def show_rows(self, rows: Sequence[Row]) -> None:
        for old in self._rows:
            old.hide()
            old.deleteLater()
        self._rows = rows
        self._column.set_parts(rows)


def _open(address: str) -> None:
    if address:
        QDesktopServices.openUrl(QUrl(address))


__all__ = ["Reading"]
