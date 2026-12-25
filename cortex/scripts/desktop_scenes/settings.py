"""Settings: every page of the frame, in every state it can be in."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from functools import partial
from typing import Any, Literal
from zoneinfo import ZoneInfo

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication, QWidget

from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.settings.diagnostics import DiagnosticsPage
from cortex.apps.desktop_shell.views.settings.general import GeneralPage
from cortex.apps.desktop_shell.views.settings.health import System
from cortex.apps.desktop_shell.views.settings.interruptions import InterruptionsPage
from cortex.apps.desktop_shell.views.settings.leaf import WIDEST, Leaf
from cortex.apps.desktop_shell.views.settings.macs import MacsPage
from cortex.apps.desktop_shell.views.settings.page import PLACES, SettingsPage
from cortex.apps.desktop_shell.views.settings.speaking import REASONS
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.realtime import (
    Happened,
    LookView,
    Measured,
    StateUpdatePayload,
    StoreHealth,
)
from cortex.libs.schemas.views import MacsView, MacView, Quieted, SpokenView
from cortex.scripts.desktop_scenes import STOPPED, Scene, documents
from cortex.services.presentation.words import Calendar

QUIET = {
    **dict.fromkeys(("monday", "tuesday", "wednesday", "thursday", "friday"), [[9, 11], [18, 24]]),
    **dict.fromkeys(("saturday", "sunday"), [[0, 24]]),
}
NIGHTS = dict.fromkeys(("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"), [[0, 7], [22, 24]])
UNEVEN = {
    "monday": [[8, 10], [14, 16]], "tuesday": [[10, 12]], "wednesday": [[8, 10], [16, 18]], "thursday": [[13, 17]],
    "friday": [[9, 11]], "saturday": [[0, 9]], "sunday": [[0, 10], [20, 24]],
}
AT = 1_797_949_680_000
"""When it is in all of these pictures."""
_REFUSED = "It could not be written down"


def calendar(hours24: bool = True) -> Calendar:
    return Calendar(ZoneInfo("Europe/Berlin"), hours24)


def scenes() -> Iterator[Scene]:
    for page, of_the_page in {
        "settings": _of_general(), "interruptions": _of_interruptions(), "macs": _of_the_macs(),
        "diagnostics": _of_diagnostics(),
    }.items():
        for state, scene in of_the_page.items():
            yield Scene(f"{page}, {state}" if state else page, scene, view=True, foreign=state in _TYPING)


_TYPING = frozenset({
    "a first link", "entering a code", "nonsense typed", "a new door key", "renaming",
})
"""There is a text cursor in them, and that is macOS's own."""
States = dict[str, Callable[[], QWidget]]


def _of_general() -> States:
    return {
        "general": _general,
        "not in the folder of applications": partial(_general, login=None),
        "not at login": partial(_general, login="off"),
        "held back by macOS": partial(_general, login="held back"),
        "refused by macOS": partial(_general, login="off", why_not="macOS has not answered."),
        "not running": partial(_general, running=False),
        "as small as it gets": partial(_interruptions, size=SettingsPage.LEAST),
    }


def _of_interruptions() -> States:
    return {
        "at first": _interruptions,
        **{name: partial(_interruptions, then=partial(_hear, name)) for name in documents("spoken")},
        "silent, and nobody answers": partial(_interruptions, then=_speak_in_vain),
        "silent, as small as it gets": partial(
            _interruptions, size=SettingsPage.LEAST, then=partial(_hear, "silent about one", below=True)
        ),
        "when to offer a break": partial(_interruptions, then=lambda page: page.offered.findChildren(Ask)[0].open()),
        "no breaks": partial(_interruptions, offer_breaks="never"),
        "drawn": partial(_interruptions, quiet_hours=QUIET, offer_breaks="every"),
        "other hours each day": partial(_interruptions, quiet_hours=UNEVEN),
        "by the 12-hour clock": partial(
            _interruptions, hours24=False, quiet_hours=NIGHTS, suggestions_an_hour=None
        ),
        "by the 12-hour clock, as small as it gets": partial(
            _interruptions, hours24=False, quiet_hours=NIGHTS, size=SettingsPage.LEAST, then=_scroll_to_the_week
        ),
        "by the keyboard": partial(_interruptions, quiet_hours=QUIET, then=_at_ten),
        "cleared": partial(_interruptions, quiet_hours=QUIET, then=lambda page: page.wipe.click()),
        "a question": partial(_interruptions, then=lambda page: page.findChildren(Ask)[0].open()),
        "nothing to speak about": partial(_interruptions, reasons_off=[name for name, *_ in REASONS]),
        "off": partial(_interruptions, suggestions=False),
        "refused": partial(_interruptions, refused=True, offer_breaks="every"),
    }


def _of_the_macs() -> States:
    alone, linked, key, copy = (
        documents("macs")[name] for name in ("alone", "linked", "another door key", "a copy")
    )
    return {
        **{name: partial(_macs, document) for name, document in documents("macs").items()},
        "before the first document": partial(_macs, None),
        "not running": partial(_macs, linked, running=False),
        "a first link": partial(_macs, alone, _begin("beginning")),
        "entering a code": partial(_macs, alone, _begin("entering")),
        "nonsense typed": partial(_macs, alone, _type_nonsense),
        "a new door key": partial(_macs, key, _begin("giving the key")),
        "to be linked again": partial(_macs, copy, _begin("again")),
        "renaming": partial(_macs, linked, lambda page: page.rows[0].begin_naming()),
        "before unlinking": partial(_macs, linked, _ask_to_unlink),
        "before leaving": partial(_macs, linked, lambda page: page.leaving.ask.open()),
        "waiting for an answer": partial(_macs, linked, _link_another),
        "nobody answers": partial(_macs, linked, _in_vain),
        "eight of them": partial(_macs, _eight(linked)),
    }


def _of_diagnostics() -> States:
    well, lately = told("chrome", "vscode"), told("chrome", "vscode", happened=HAPPENED)
    return {
        "": partial(_diagnostics, lately),
        "out of touch": partial(_diagnostics, well, macs="out of touch"),
        "a copy": partial(_diagnostics, well, macs="a copy"),
        "one Mac, nothing connected": partial(_diagnostics, told(), macs="alone"),
        "a full disk": partial(_diagnostics, told("chrome", "vscode", degraded=True)),
        "at the beginning": partial(_diagnostics, None),
        "nobody answers": partial(_diagnostics, None, then=lambda page: page._fall_silent()),
        "paused": partial(_diagnostics, None, then=_quieted(
            "pause", "Paused until 16:32", "From Mac Studio, at 15:20. Nothing is measured or suggested."
        )),
        "a quiet hour": partial(_diagnostics, well, then=_quieted("quiet", "No suggestions until 18:00")),
        "nothing to speak about": partial(_diagnostics, well, suggestions=False),
        "not running": partial(_diagnostics, None, running=False),
        "a report": partial(_diagnostics, lately, then=lambda page: page.report.open(True)),
        "a report on its way": partial(_diagnostics, well, then=lambda page: page.report.send.click()),
        "the camera opens": partial(_diagnostics, well, then=lambda page: page.look.button.click()),
        **{state: partial(_diagnostics, well, then=_look(view)) for state, view in LOOKS.items()},
    }


# -- the frame --------------------------------------------------------------


def framed(name: str, page: Leaf, store: Store, size: tuple[int, int] | None = None) -> AppWindow:
    """One page in the frame, in a window as high as the page, or of this very size."""

    pages: dict[str, Callable[[], QWidget]] = {other: QWidget for other, _ in PLACES}
    frame = SettingsPage({**pages, name: lambda: page}, store)
    frame.open(name)
    window = AppWindow("Settings", size or SettingsPage.SIZE, (1, 1))
    Column(window).put(frame, takes_the_rest=True)
    if size is None:
        window.resize(window.width(), max(SettingsPage.LEAST[1], page.column.heightForWidth(WIDEST) + 60))
    return window


def _kept(running: bool = True, **chosen: Any) -> Store:
    store = Store()
    store.hear({"settings": chosen})
    if not running:
        store.lose(STOPPED)
    return store


def _general(*, running: bool = True, login: Any = "on", why_not: str = "") -> QWidget:
    store = _kept(running)
    page = GeneralPage(store, {})
    page.apply_login(login, why_not)
    return framed("general", page, store)


def _interruptions(
    *, hours24: bool = True, refused: bool = False, size: tuple[int, int] | None = None,
    then: Callable[[InterruptionsPage], object] = lambda page: None, **chosen: Any
) -> QWidget:
    store = _kept(**chosen)
    page = InterruptionsPage(store, calendar=lambda: calendar(hours24))
    window = framed("interruptions", page, store, size)
    if refused:
        names = ("suggestions_an_hour", "quiet_hours", "offer_breaks")
        store.hear({"settings": chosen, "refused": dict.fromkeys(names, _REFUSED)})
        window.resize(window.width(), page.column.heightForWidth(WIDEST))
    then(page)
    return window


def _hear(state: str, page: InterruptionsPage, *, below: bool = False) -> None:
    """What came of what Cortex has said. ``below``: somebody has scrolled down to it."""

    page.apply_spoken(SpokenView.model_validate(documents("spoken")[state]))
    if below:
        page.window().show()
        QApplication.processEvents()
        page.verticalScrollBar().setValue(page.verticalScrollBar().maximum())


def _speak_in_vain(page: InterruptionsPage) -> None:
    _hear("silent about one", page)
    _, line = page.silenced["adrift"]
    line.button.click()
    for waiting in line.findChildren(Waiting):
        waiting.give_up()


def _scroll_to_the_week(page: InterruptionsPage) -> None:
    page.window().show()
    QApplication.processEvents()
    page.verticalScrollBar().setValue(page.quiet_hours.mapTo(page.content, QPoint(0, 0)).y() - 60)


def _at_ten(page: InterruptionsPage) -> None:
    window = page.window()
    window.show()
    window.activateWindow()
    while not window.isActiveWindow():
        QApplication.processEvents()
    page.quiet_hours.go((1, 9))


# -- the Macs ---------------------------------------------------------------


def _macs(
    document: dict[str, Any] | None, then: Callable[[MacsPage], object] = lambda page: None, *,
    running: bool = True,
) -> QWidget:
    store = _kept(running)
    page = MacsPage(store, calendar=calendar)
    if document is not None:
        page.apply(MacsView.model_validate(document))
    window = framed("macs", page, store)
    then(page)
    window.resize(window.width(), max(SettingsPage.LEAST[1], page.column.heightForWidth(WIDEST) + 60))
    return window


def _begin(doing: Any) -> Callable[[MacsPage], None]:
    return lambda page: page.begin(doing)


def _type_nonsense(page: MacsPage) -> None:
    page.begin("beginning")
    form = page.beginning.form
    assert form is not None
    form.fields[0].line.setText("my relay at home")
    form.send()


def _ask_to_unlink(page: MacsPage) -> None:
    ask = page.rows[1].unlink
    assert ask is not None
    ask.open()


def _link_another(page: MacsPage) -> None:
    page.beginning.buttons[0].click()


def _in_vain(page: MacsPage) -> None:
    _link_another(page)
    page.sharing.rows["goals"].control.click()
    page.refuse("The relay can’t be reached")


def _eight(linked: dict[str, Any]) -> dict[str, Any]:
    """As many as there can be, and all with names."""

    names = (
        "实验室靠窗的那台工作站", "The MacBook Pro I carry around between the two offices and home",
        "Mac mini", "iMac", "办公室", "Lecture hall", "Old one",
    )
    others = [
        MacView(id=f"mac{at}", label=name, line="Last here on 3 Dec").model_dump()
        for at, name in enumerate(names)
    ]
    return {**linked, "title": "Eight Macs are linked.", "macs": [linked["macs"][0], *others]}


# -- Diagnostics ------------------------------------------------------------

_JUST_NOW = AT - 240_000
LOOKS = {
    "after a look": LookView(
        at=_JUST_NOW, pulse=Measured(value=71.6, sure=0.97, witnessed=True),
        breathing=Measured(value=14.2, sure=0.84),
    ),
    "a first look": LookView(
        at=_JUST_NOW, pulse=Measured(value=71.6, sure=0.97), breathing=Measured(value=14.2, sure=0.95)
    ),
    "a look that saw little": LookView(
        at=_JUST_NOW, pulse=Measured(why="too dark"), breathing=Measured(why="no shoulders")
    ),
    "looking": LookView(until=AT + 42_000),
    "no look now": LookView(refused="you are on a call"),
    "no look without macOS": LookView(refused="macOS doesn’t let Cortex use the camera", by_macos=True),
}
HAPPENED = (
    (0, "Chrome connected."), (4 * 60_000, "The camera was open for 60 seconds, because you asked for a look."),
    (90 * 60_000, "VS Code disconnected."), (20 * 3_600_000, "Cortex started."),
)
"""So long before this moment."""


def told(*connected: str, happened: Any = (), **store: Any) -> StateUpdatePayload:
    """What Cortex says while somebody has Diagnostics open."""

    return StateUpdatePayload(
        store=StoreHealth(**store), connected_clients=sorted({"desktop", *connected}),
        happened=[Happened(at=AT - ago, text=text) for ago, text in happened],
    )


def _diagnostics(
    update: StateUpdatePayload | None, *, macs: str = "linked", running: bool = True,
    then: Callable[[DiagnosticsPage], object] = lambda page: None, **chosen: Any
) -> QWidget:
    store = _kept(running, **chosen)
    page = DiagnosticsPage(store, calendar=calendar, system=System("0.7.0", "15.6", "arm64"), clock=lambda: AT)
    page.apply_macs(MacsView.model_validate(documents("macs")[macs]))
    window = framed("diagnostics", page, store)
    window.show()
    while not page.seen.now:
        QApplication.processEvents()
    if update is not None:
        page.apply_state(update)
    then(page)
    # Time stands still in a picture.
    page.look._second.stop()
    window.resize(window.width(), max(SettingsPage.LEAST[1], page.column.heightForWidth(WIDEST)))
    return window


def _look(view: LookView) -> Callable[[DiagnosticsPage], None]:
    def ask_and_answer(page: DiagnosticsPage) -> None:
        page.look.button.click()
        page.apply_look(view)

    return ask_and_answer


def _quieted(kind: Literal["quiet", "pause"], title: str, detail: str = "") -> Callable[[DiagnosticsPage], None]:
    return lambda page: page.apply_quieted(Quieted(kind=kind, until=AT, title=title, detail=detail))
