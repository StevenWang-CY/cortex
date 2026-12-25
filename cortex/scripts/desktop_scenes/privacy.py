"""Whether anything leaves this Mac, and what is kept on it."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from functools import partial

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.settings.privacy import PrivacyPage
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.scripts.desktop_scenes import STOPPED, Scene


def scenes() -> Iterator[Scene]:
    ways: dict[str, Callable[[], PrivacyPage]] = {
        "nothing leaves": privacy_page,
        "linked": lambda: privacy_page(linked=True),
        "Claude is on": lambda: privacy_page(claude=True),
        "Claude is on, linked": lambda: privacy_page(claude=True, linked=True),
        "Claude goes ahead": lambda: privacy_page(claude=True, ahead=True),
        "a copy is being saved": _saving,
        "a copy was saved": _saved,
        "a copy was not saved": lambda: _saved("There is no room left on the disk."),
        "erase, open": lambda: _asking(linked=False),
        "erase on all Macs, open": lambda: _asking(linked=True),
        "erased": _erased,
        "not running": _not_running,
    }
    for name, make in ways.items():
        yield Scene(f"privacy, {name}", partial(_page, make), view=True)


def privacy_page(*, claude: bool = False, linked: bool = False, ahead: bool = False) -> PrivacyPage:
    store = Store()
    store.hear({"settings": {"claude": claude, "claude_ahead": {} if ahead else None}})
    page = PrivacyPage(store, where=lambda _, name: f"/somewhere/{name}")
    page.apply_linked(linked)
    return page


def _saving() -> PrivacyPage:
    page = privacy_page()
    page.kept_here.save.click()
    return page


def _saved(trouble: str = "") -> PrivacyPage:
    page = _saving()
    page.apply_copy("/somewhere/Cortex 2026-12-24.json", trouble)
    return page


def _asking(*, linked: bool) -> PrivacyPage:
    page = privacy_page(linked=linked)
    (page.kept_here.erase_all if linked else page.kept_here.erase_here).open()
    return page


def _erased() -> PrivacyPage:
    page = privacy_page(linked=True)
    page.apply_erased(["One tab in Chrome may stay open.", "VS Code has not said that it has erased everything."])
    return page


def _not_running() -> PrivacyPage:
    page = privacy_page()
    page._store.lose(STOPPED)
    page.kept_here.save.click()
    return page


def _page(make: Callable[[], PrivacyPage]) -> QWidget:
    window = AppWindow("Gallery", (660, 640))
    Column(window).put(make(), takes_the_rest=True)
    return window
