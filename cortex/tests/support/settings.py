"""Pages of Settings in their frame, and what a person finds on them: by the words, not by the names
in the code."""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QExposeEvent, QRegion, QWindow
from PySide6.QtWidgets import QApplication, QWidget

from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.page import Page
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.settings.page import SettingsPage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.libs.schemas.views import MacsView
from cortex.scripts.desktop_scenes import documents
from cortex.tests.support.desktop import pump


def dialling(state: str, **changes: Any) -> MacsView:
    """The same Macs, while Cortex tries once more to get through to the relay."""

    dials = {"trouble": None, **documents("macs")["connecting"], **changes}
    view = MacsView.model_validate({**documents("macs")[state], **{
        name: dials[name] for name in ("state", "title", "detail", "trouble", *changes)
    }})  # fmt: skip
    if (trouble := view.trouble) is None:
        return view
    return view.model_copy(update={"title": trouble.title, "detail": trouble.text})


def running(**settings: Any) -> tuple[Store, list[dict[str, Any]]]:
    """A store that hears a Cortex, and all that Cortex heard."""

    heard: list[dict[str, Any]] = []
    store = Store(send=heard.append)
    store.hear({"settings": settings})
    return store, heard


def opened(window: AppWindow) -> AppWindow:
    window.show()
    window.activateWindow()
    pump()
    return window


def frame_of(window: AppWindow) -> SettingsPage:
    frame = window.findChild(SettingsPage)
    assert frame is not None
    return frame


def row_of(page: QWidget, title: str) -> Row:
    """The one that a person reads under this name."""

    found = [row for row in page.findChildren(Row) if row.title.text() == title and row.isVisibleTo(page)]
    assert len(found) == 1, f"{title!r}: {len(found)} of them"
    return found[0]


def control_of(page: QWidget, title: str) -> Any:
    """The switch or the question beside these words."""

    row = row_of(page, title)
    found = row.findChild(Ask) or row.findChild(Switch)
    assert found is not None, f"beside {title!r} there is nothing to press"
    return found


def button(page: QWidget, words: str) -> Button:
    found = [one for one in page.findChildren(Button) if one.isVisible() and one.words == words]
    assert len(found) == 1, f"{words!r}: {len(found)} of them"
    return found[0]


def in_sight(part: QWidget, page: Page) -> bool:
    """Whether all of it can be seen as the page stands now."""

    there = QRect(part.mapTo(page.viewport(), QPoint(0, 0)), part.size())
    return part.isVisible() and page.viewport().rect().contains(there)


class Glass:
    """A window whose screen can be covered. Without a real screen nobody else could do that."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.clear = True
        real = QWindow.isExposed
        monkeypatch.setattr(QWindow, "isExposed", lambda window: self.clear and real(window))

    def cover(self, window: QWidget, covered: bool) -> None:
        self.clear = not covered
        QApplication.sendEvent(window.windowHandle(), QExposeEvent(QRegion()))
        pump()
