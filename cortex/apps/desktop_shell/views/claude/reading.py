"""What there is to read: the words that would go, and then what came of them."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.metrics import BLOCK, HAIR, SECTION, SNUG
from cortex.apps.desktop_shell.ui.arrange import Bar, Column, present
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.group import Group
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.text import Text
from cortex.apps.desktop_shell.views.claude.anew import compare
from cortex.apps.desktop_shell.views.claude.outcome import Answer, Trouble, proves_whose_it_is
from cortex.apps.desktop_shell.views.claude.quoted import Quoted
from cortex.apps.desktop_shell.views.claude.what_goes import Prepared, first_line
from cortex.apps.desktop_shell.views.settings.leaf import Leaf, Paragraph


class Reading(Leaf):
    """One request, and in its place what came of it."""

    def __init__(self) -> None:
        super().__init__()
        self.words = Words()
        self.answer = Reply()
        self.add(self.words, BLOCK)
        self.add(self.answer)

    def show_request(self, prepared: Prepared, known: str) -> None:
        """``known``: the words that were here before, if this is the same request anew."""

        self.words.show_request(prepared, known)
        self.verticalScrollBar().setValue(0)

    def tell_where_it_goes(self, prepared: Prepared, *, going: bool) -> None:
        """``going``: it has just been sent."""

        self._tell(*first_line(prepared, going=going), self.words)

    def show_answer(self, answer: Answer) -> None:
        self.answer.show_answer(answer)
        self._tell(
            "Claude has answered.", "This is what came back. Nothing on this Mac was changed by it.",
            self.answer,
        )
        self.verticalScrollBar().setValue(0)

    def show_trouble(self, trouble: Trouble) -> None:
        self._tell(trouble.title, trouble.text, None)
        self.verticalScrollBar().setValue(0)

    def _tell(self, line: str, about: str, there: QWidget | None) -> None:
        self.first_line.tell(line)
        self.about.setText(about)
        for part in (self.words, self.answer):
            present(part, part is there)


class Words(QWidget):
    """The words, what became of each kind of thing, and who would keep them how long."""

    def __init__(self) -> None:
        super().__init__()
        self.news = Paragraph()
        self.quoted = Quoted()
        whole = Group("The request, word for word")
        Column(whole).put(self.quoted)
        self._kinds = _Rows()
        self._rules = Paragraph()
        self._at = ""
        self.rules = Button("Read their rules")
        self.rules.clicked.connect(lambda: _open(self._at))
        link = Bar()
        link.put(self.rules)
        column = Column(self)
        column.put(self.news)
        column.put(whole, SNUG)
        column.put(Text("What you chose", "head"), SECTION)
        column.put(self._kinds, HAIR)
        column.put(Text("How long they keep it", "head"), SECTION)
        column.put(self._rules, HAIR)
        column.put(link, HAIR)

    def show_request(self, prepared: Prepared, known: str = "") -> None:
        """``known``: the words that were here before, if this is the same request anew."""

        anew = compare(known, prepared.words) if known else None
        self.news.setText(anew.line if anew is not None else "")
        self.quoted.quote(prepared.words, anew.new if anew is not None and anew.new else None)
        self._kinds.show_rows([
            Row(kind.name, "", Text(kind.text, "body", "ink_3")) for kind in prepared.kinds
        ])
        self._rules.setText(prepared.rules)
        self._at = prepared.rules_at if proves_whose_it_is(prepared.rules_at) else ""
        present(self.rules, bool(self._at))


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

    def show_answer(self, answer: Answer) -> None:
        self._headline.setText(answer.headline)
        self._summary.setText(answer.summary)
        there = Button("Open it") if answer.address else None
        if there is not None:
            there.clicked.connect(lambda: _open(answer.address))
        self._step.show_rows([Row(answer.step, answer.where, there)] if answer.step else [])


class _Rows(QWidget):
    """Rows that are made anew for each request."""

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
