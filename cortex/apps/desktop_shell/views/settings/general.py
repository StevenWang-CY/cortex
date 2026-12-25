"""General: when Cortex starts, what a new tab shows, and how large everything is here."""

from __future__ import annotations

from collections.abc import MutableMapping
from typing import Any, Literal

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.ask import Ask
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.views.settings.leaf import Leaf, Told, on_off
from cortex.apps.desktop_shell.views.settings.size import SIZES, choose_size, chosen_size
from cortex.apps.desktop_shell.views.settings.store import MOMENT, Store
from cortex.apps.desktop_shell.views.waiting import Waiting

Login = Literal["on", "off", "held back"]
"""How macOS has it. ``held back``: it was asked for, and somebody has to allow it."""


class GeneralPage(Leaf):
    """Whether Cortex opens at login is kept by macOS, so the page is told and does not remember.

    ``login_look_wanted`` asks how it is, each time somebody comes: it can be changed in System
    Settings, too. ``login_wanted`` asks for it or for its end, ``login_items_wanted`` for the
    place in System Settings where it is allowed. ``apply_login`` is the answer to the first two.
    """

    login_look_wanted = Signal()
    login_wanted = Signal(bool)
    login_items_wanted = Signal()

    def __init__(self, store: Store, kept: MutableMapping[str, Any]) -> None:
        """``kept`` outlives the app: how large somebody wants everything in it."""

        super().__init__(MOMENT, "Closing this window does not stop it. Quit is in the menu bar.")
        self._switch = Switch()
        self._switch.clicked.connect(self._ask_for_login)
        self._login: Login | None = None
        self.login = Told("Open at login", "", self._switch)
        self.login.acted.connect(self.login_items_wanted)
        self._answer = Waiting(self)
        self._answer.lost.connect(lambda: self.apply_login(self._login, "macOS has not answered."))
        self.back.connect(self.login_look_wanted)

        rows = QWidget()
        listed = Column(rows)
        for row in (
            self.login, on_off(store, "new_tab_page", "Your day on new tabs", "In Chrome and Edge."),
            _Size(kept),
        ):
            listed.put(row)
        self.add(rows)
        self.have(self.login, False)

    def _ask_for_login(self, on: bool) -> None:
        self.login.tell("")
        self._answer.begin()
        self.login_wanted.emit(on)

    def apply_login(self, login: Login | None, why_not: str = "") -> None:
        """How it is now, or ``None`` if this Cortex cannot do that, for example because it is
        not in the folder of applications. ``why_not``: macOS refused, and it is as before."""

        self._login = login
        self._answer.end()
        self._switch.setChecked(login in ("on", "held back"))
        self.first_line.tell(
            "Cortex starts when you log in." if login == "on" else "Cortex starts when you open it."
        )
        if login == "held back" and not why_not:
            self.login.tell("macOS wants you to allow this first.", "Open Login Items", in_view=False)
        else:
            self.login.tell(why_not)
        self.have(self.login, login is not None)


class _Size(Told):
    """It holds from the next start of the app, and the row says so as soon as it is another one."""

    def __init__(self, kept: MutableMapping[str, Any]) -> None:
        self._kept, self._in_force = kept, chosen_size(kept)
        self._ask = Ask("", "How large everything is", [(name, name) for name in SIZES])
        super().__init__("Size", "", self._ask)
        self._ask.answered.connect(self._choose)
        self._show()

    def _choose(self, name: object) -> None:
        choose_size(self._kept, str(name))
        self._show()

    def _show(self) -> None:
        now = chosen_size(self._kept)
        self._ask.button.setText(now)
        self._ask.holds = now, now
        self.set_help("" if now == self._in_force else "From the next start.")


__all__ = ["GeneralPage", "Login"]
