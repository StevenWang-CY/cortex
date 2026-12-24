"""Several pages in one place, one of which is shown. Each is built when somebody goes there."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QStackedLayout, QWidget

from cortex.apps.desktop_shell.bootstrap import has_log
from cortex.apps.desktop_shell.mistakes import apart
from cortex.apps.desktop_shell.theme.metrics import GUTTER, SECTION
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.ui.state import StateView
from cortex.apps.desktop_shell.views.remedies import SAYS

_CANNOT: Final = "This page can’t be shown."


class Stack(QStackedLayout):
    """One that cannot be built takes none of the others along. A sentence stands in its place, and
    whoever goes there again has it tried once more."""

    remedy_wanted = Signal(str)
    """Somebody wants to know why a page is not there: a ``Remedy``."""

    def __init__(self, pages: Mapping[str, Callable[[], QWidget]]) -> None:
        """``pages`` builds each of them, by its name. The first that somebody asks for is shown at
        once, so the stack has to be in its window by then: Qt would open one for the page alone."""

        super().__init__()
        self._build = pages
        self._built: dict[str, QWidget] = {}
        self._instead: _Instead | None = None

    def has(self, name: str) -> bool:
        """Whether this page is built, and is not only spoken of."""

        return name in self._built

    def page(self, name: str) -> QWidget:
        """The page of this name, or what stands in its place."""

        if name not in self._built:
            page = apart(self._build[name])
            if page is None:
                return self._what_stands_instead()
            self._built[name] = page
            self.addWidget(page)
        return self._built[name]

    def build_all(self) -> int:
        """Also those that nobody has gone to. Says how many there are."""

        for name in self._build:
            self.page(name)
        return len(self._built)

    def _what_stands_instead(self) -> QWidget:
        if self._instead is None:
            self._instead = _Instead()
            self._instead.words.acted.connect(lambda: self.remedy_wanted.emit("log"))
            self.addWidget(self._instead)
        self._instead.words.tell(_CANNOT, act=SAYS["log"] if has_log() else "")
        return self._instead


class _Instead(Page):
    """Its words begin where those of the page would."""

    LEAST: Final = (480, 420)

    def __init__(self) -> None:
        super().__init__(side=GUTTER, top=SECTION)
        self.words = StateView("")
        self.column.put(self.words)


__all__ = ["Stack"]
