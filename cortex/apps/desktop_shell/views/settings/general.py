"""General: when Cortex starts, what a new tab shows, and when a day is over."""

from __future__ import annotations

from typing import Final, Literal

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.views.settings.leaf import Leaf, Told, on_off
from cortex.apps.desktop_shell.views.settings.store import MOMENT, Store
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.services.presentation.hours import NIGHT_ENDS
from cortex.services.presentation.words import number

Login = Literal["on", "off", "held back"]
"""How macOS has it. ``held back``: it was asked for, and somebody has to allow it."""

_MORNING: Final = f"{number(NIGHT_ENDS)} in the morning"


class GeneralPage(Leaf):
    """Whether Cortex opens at login is kept by macOS, so the page is told and does not remember.

    ``login_look_wanted`` asks how it is, each time somebody comes: it can be changed in System
    Settings, too. ``login_wanted`` asks for it or for its end, ``login_items_wanted`` for the
    place in System Settings where it is allowed. ``apply_login`` is the answer to the first two.
    """

    login_look_wanted = Signal()
    login_wanted = Signal(bool)
    login_items_wanted = Signal()

    def __init__(self, store: Store) -> None:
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
            self.login,
            on_off(
                store, "new_tab_page", "Your day on new tabs",
                "In Chrome and Edge a new tab shows today’s line, and what you can go on with.",
            ),
            Row(
                f"A day is over at {_MORNING}",
                "What you do after midnight still belongs to it. If you end it yourself, Cortex is"
                " silent and measures nothing until then.",
            ),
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


__all__ = ["GeneralPage", "Login"]
