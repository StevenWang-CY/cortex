"""Browser and editor, in every way they can stand."""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import TypeVar

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.window import AppWindow
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.programs.known import KNOWN
from cortex.apps.desktop_shell.views.programs.model import Found
from cortex.apps.desktop_shell.views.programs.this_mac import MISPLACED, CannotConnect, Installed
from cortex.apps.desktop_shell.views.settings.programs import ProgramsPage
from cortex.libs.schemas.realtime import Connected
from cortex.scripts.desktop_scenes import Scene

T = TypeVar("T")

NOT_THERE, SET_UP, LOST = Found(False), Found(True), Found(True, reaches=False)
OFF, OLD = Found(True, enabled=False), Found(True, old=True)


class OneMac:
    """A Mac on which everything is as the scene says, and nothing takes any time."""

    def __init__(
        self, found: dict[str, Found], *, misplaced: str = "", opens: bool = True,
        refuses: str = "",
    ) -> None:
        self.found = found
        self.misplaced = misplaced
        self.opens = opens
        self.refuses = refuses

    def installed(self) -> Sequence[Installed]:
        return [Installed(one, Path("/Applications") / one.bundle) for one in KNOWN if one.id in self.found]

    def look(self, one: Installed) -> Found:
        return self.found[one.program.id]

    def glance(self, one: Installed) -> Found:
        return replace(self.found[one.program.id], reaches=True)

    def connect(self, one: Installed) -> Path | None:
        if self.refuses:
            raise CannotConnect(self.refuses)
        if one.program.kind == "editor":
            self.found[one.program.id] = SET_UP
            return None
        return Path("/Applications/Cortex.app/Contents/Resources") / f"browser_extension_{one.program.id}"

    def open_page(self, one: Installed) -> bool:
        return self.opens

    def renew(self) -> bool:
        return False


class AtOnce(Errands):
    """Nobody has to wait for an answer."""

    def run(
        self, asker: QObject, work: Callable[[], T], then: Callable[[T], None],
        failed: Callable[[Exception], None],
    ) -> None:
        try:
            found = work()
        except Exception as error:
            failed(error)
        else:
            then(found)


def talking(*names: str) -> Connected:
    """What Cortex says when these are connected: by their ids in ``KNOWN``, or an editor by the
    name that it gives itself."""

    known = {one.id: one for one in KNOWN}

    def told(name: str) -> dict[str, str]:
        one = known.get(name)
        if one is None:
            return {"kind": "vscode", "name": name}
        return {"kind": one.speaks_as, "name": one.full_name if one.kind == "editor" else ""}

    return Connected.model_validate({"programs": [told(name) for name in names]})


def programs_on(mac: OneMac, connected: Collection[str] = (), press: Sequence[str] = ()) -> Programs:
    programs = Programs(mac, copy=lambda text: None, errands=AtOnce())
    programs.hear(talking(*connected))
    programs.look()
    for name in press:
        programs.connect_to(name)
    return programs


def scenes() -> Iterator[Scene]:
    nothing = {"chrome": NOT_THERE, "vscode": NOT_THERE}
    all_of_them = {one.id: NOT_THERE for one in KNOWN}
    ways: dict[str, Callable[[], Programs]] = {
        "nothing connected": lambda: programs_on(OneMac(dict(nothing))),
        "steps in Chrome": lambda: programs_on(OneMac(dict(nothing)), press=["chrome"]),
        "steps in Edge, half way": _half_way,
        "the page did not open": lambda: programs_on(OneMac(dict(nothing), opens=False), press=["chrome"]),
        "it was there before": lambda: programs_on(OneMac({"chrome": SET_UP}), press=["chrome"]),
        "set up": lambda: programs_on(OneMac({"chrome": SET_UP, "vscode": SET_UP})),
        "cannot find Cortex": lambda: programs_on(OneMac({"chrome": LOST, "vscode": SET_UP}), ["vscode"]),
        "an editor from before the update": lambda: programs_on(
            OneMac({"chrome": SET_UP, "vscode": OLD, "cursor": OLD}), ["cursor"]
        ),
        "an editor was updated": lambda: programs_on(
            OneMac({"vscode": OLD, "cursor": OLD}), ["cursor"], press=["vscode", "cursor"]
        ),
        "switched off in Chrome": lambda: programs_on(OneMac({"chrome": OFF, "vscode": SET_UP}), ["vscode"]),
        "others that it does not know": lambda: programs_on(OneMac({"vscode": SET_UP}), ["chrome", "Windsurf"]),
        "both connected": lambda: programs_on(OneMac({"chrome": SET_UP, "vscode": SET_UP}), ["chrome", "vscode"]),
        "one of two editors": lambda: programs_on(
            OneMac({"chrome": SET_UP, "vscode": SET_UP, "cursor": SET_UP}), ["chrome", "cursor"]
        ),
        "it did not work": lambda: programs_on(
            OneMac(dict(nothing), refuses="VS Code did not finish within a minute. Quit it, then try again."),
            press=["vscode"],
        ),
        "every program there is": lambda: programs_on(OneMac(all_of_them), press=["edge"]),
        "none here": lambda: programs_on(OneMac({})),
        "in the wrong folder": lambda: programs_on(OneMac(dict(nothing), misplaced=MISPLACED)),
    }
    for name, make in ways.items():
        yield Scene(f"browser and editor, {name}", partial(_page, make), view=True)


def _half_way() -> Programs:
    mac = OneMac({"edge": NOT_THERE, "cursor": SET_UP})
    programs = programs_on(mac, press=["edge"])
    mac.found["edge"] = SET_UP
    programs.look_for_extensions()
    return programs


def _page(make: Callable[[], Programs]) -> QWidget:
    window = AppWindow("Gallery", (660, 640))
    page = ProgramsPage(make())
    Column(window).put(page, takes_the_rest=True)
    return window
