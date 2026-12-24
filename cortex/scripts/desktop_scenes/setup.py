"""The first day, stop by stop."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.theme.motion import FirstLook
from cortex.apps.desktop_shell.views.claude.keychain import Drawer
from cortex.apps.desktop_shell.views.now import Away
from cortex.apps.desktop_shell.views.programs.connecting import Programs
from cortex.apps.desktop_shell.views.programs.this_mac import MISPLACED
from cortex.apps.desktop_shell.views.settings.older import OWN_SITES
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.setup.progress import STOPS, Progress
from cortex.apps.desktop_shell.views.setup.window import SetupWindow
from cortex.libs.config.settings import ProviderId
from cortex.scripts.desktop_scenes import STOPPED, Scene, after
from cortex.scripts.desktop_scenes.claude import NoKeys, stands
from cortex.scripts.desktop_scenes.programs import (
    NOT_THERE,
    OLD,
    SET_UP,
    AtOnce,
    OneMac,
    programs_on,
)
from cortex.scripts.desktop_scenes.today import ZONE
from cortex.services.presentation.words import Calendar


def scenes() -> Iterator[Scene]:
    apart = {"chrome": NOT_THERE, "vscode": NOT_THERE}
    ways: dict[str, Callable[[], SetupWindow]] = {
        "what it does": lambda: setup_at(0),
        "focus and strain": lambda: setup_at(1),
        "Claude": lambda: setup_at(2),
        "Claude, a key was pasted": _pasted,
        "Claude, whether the key works is asked": _asked,
        "Claude, nobody takes the key": lambda: _refused("the key is not taken"),
        "Claude, the key of an organization": lambda: _refused("a key for a whole organization"),
        "Claude, switched on through Amazon": lambda: setup_at(2, claude=True, through="bedrock"),
        "Claude, a key from before": lambda: setup_at(2, keys=NoKeys("direct")),
        "Claude, switched on": lambda: setup_at(2, claude=True),
        "browser and editor": lambda: setup_at(3, programs_on(OneMac(dict(apart)))),
        "browser and editor, steps": lambda: setup_at(3, programs_on(OneMac(dict(apart)), press=["chrome"])),
        "browser and editor, connected": lambda: setup_at(
            3, programs_on(OneMac({"chrome": SET_UP, "vscode": NOT_THERE}), ["chrome"])
        ),
        "browser and editor, none here": lambda: setup_at(3, programs_on(OneMac({}))),
        "browser and editor, in the wrong folder": lambda: setup_at(
            3, programs_on(OneMac(dict(apart), misplaced=MISPLACED))
        ),
        "browser and editor, not running": lambda: _not_running(
            setup_at(3, programs_on(OneMac(dict(apart))))
        ),
        "another Mac": lambda: setup_at(4),
        "smallest, steps": lambda: _smallest(
            setup_at(3, programs_on(OneMac(dict(apart)), press=["chrome"]))
        ),
        "large, what it does": lambda: _large(setup_at(0)),
        "large, focus and strain": lambda: _large(setup_at(1)),
        "after an older version": lambda: setup_at(0, from_before=True),
        "after an older version, sites of their own": lambda: _with_sites(others=False),
        "after an older version, others see the screen": lambda: _with_sites(others=True),
        "after an older version, an editor from before": _an_old_editor,
        "after an older version, which still runs": lambda: _not_running(
            setup_at(0, from_before=True), after("older")
        ),
        "after an older version, which is quitting": lambda: _not_running(
            setup_at(0, from_before=True), after("giving way")
        ),
        "smallest, after an older version": lambda: _smallest(_with_sites(others=False)),
    }
    for name, make in ways.items():
        yield Scene(f"setup, {name}", partial(_window, make), view=True, foreign="pasted" in name)


class _Nobodys(Progress):
    """The first day of nobody. It is not written down."""

    def __init__(self, done: int, *, from_before: bool) -> None:
        super().__init__(Path("/nowhere/state.json"), Path("/nowhere/over"))
        self._done = {name for name, _ in STOPS[:done]}
        self.from_before = from_before
        if from_before:
            self._done |= {"what_it_does", "llm_backend", "extensions"}

    def finish(self) -> None:
        pass

    def _write(self) -> None:
        pass


def setup_at(
    place: int, programs: Programs | None = None, *, claude: bool = False, keys: Drawer | None = None,
    from_before: bool = False, through: ProviderId = "direct", kept: dict[str, Any] | None = None,
) -> SetupWindow:
    store = Store(kept)
    store.hear({"settings": {"claude": claude, "claude_through": through}})
    return SetupWindow(
        _Nobodys(place, from_before=from_before), store,
        programs or programs_on(OneMac({"chrome": NOT_THERE})), keys or NoKeys(),
        calendar=lambda: Calendar(ZONE), errands=AtOnce(), first=FirstLook({FirstLook.KEY: "an example"}),
    )


def _with_sites(*, others: bool) -> SetupWindow:
    """They had more of them than anybody reads."""

    sites = [f"{name}.example" for name in ("news", "video", "chat", "shop", "games", "forum", "maps", "music")]
    window = setup_at(0, from_before=True, kept={OWN_SITES: sites})
    window.apply_others(others)
    return window


def _an_old_editor() -> SetupWindow:
    window = setup_at(0, programs_on(OneMac({"chrome": SET_UP, "vscode": OLD}), ["chrome"]), from_before=True)
    window.go_to(3)
    return window


def _pasted() -> SetupWindow:
    window = setup_at(2)
    window.claude.key.line.line.setText("sk-ant-api03-" + "x" * 95)
    return window


def _asked() -> SetupWindow:
    """Cortex asks Anthropic, and there is no answer yet."""

    window = _pasted()
    window.claude.answer()
    window._show_foot()
    return window


def _refused(state: str) -> SetupWindow:
    window = _asked()
    window.claude.apply(stands(state))
    return window


def _smallest(window: SetupWindow) -> SetupWindow:
    window.resize(window.minimumSize())
    return window


def _large(window: SetupWindow) -> SetupWindow:
    window.resize(1440, 860)
    return window


def _not_running(window: SetupWindow, away: Away = STOPPED) -> SetupWindow:
    window._store.lose(away)
    return window


def _window(make: Callable[[], SetupWindow]) -> QWidget:
    return make()
