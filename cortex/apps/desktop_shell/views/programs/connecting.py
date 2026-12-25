"""Finds the browsers and editors, connects them, and knows how each stands.

There is one for the whole app. Settings and the first day draw the same, and what
somebody has begun in the one is still there in the other.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.programs.model import Found, Standing, who_is_heard
from cortex.apps.desktop_shell.views.programs.this_mac import CannotConnect, Installed, Mac
from cortex.libs.schemas.realtime import Connected

logger = logging.getLogger(__name__)

_UNEXPECTED = "Something went wrong here, and nothing is connected. Try once more."


class Programs(QObject):
    """``changed`` whenever something of ``standings`` or ``others`` is different."""

    changed = Signal()

    def __init__(
        self, mac: Mac, copy: Callable[[str], None], parent: QObject | None = None, *,
        errands: Errands | None = None,
    ) -> None:
        """``copy`` puts a text where a person can paste it from."""

        super().__init__(parent)
        self._mac = mac
        self._copy = copy
        self._errands = errands or Errands(self)
        self._installed: dict[str, Installed] = {}
        self._standings: dict[str, Standing] = {}
        self._rounds: dict[str, int] = {}
        """Goes up when somebody presses. A look that began before that shows how it was then."""
        self._asking: set[str] = set()
        self._folders: dict[str, Path] = {}
        """What a browser's owner has to hand to it."""
        self._company = Connected(programs=[])
        self.others: tuple[str, ...] = ()
        """Who else is talking to Cortex and is none of these: "a browser", "Windsurf"."""
        self.misplaced = ""
        """Why nobody can be connected to this copy of Cortex, and what to do about it."""
        self.looked = False
        """Whether anybody has looked yet. Until then "none" means that nobody knows."""

    @property
    def standings(self) -> tuple[Standing, ...]:
        return tuple(self._standings.values())

    def hear(self, company: Connected) -> None:
        """Whose extensions are talking to Cortex now. Without Cortex that is nobody."""

        self._company = company
        self._settle()

    def renew(self) -> None:
        """After an update: whoever was connected before still is. Nobody is asked, and if it does not
        work, the page says how it stands with that one."""

        def told(anew: bool) -> None:
            if anew and self.looked:
                self.look()

        self._errands.run(
            self, self._mac.renew, told,
            lambda error: logger.warning("A browser was not told anew where Cortex is: %s", error),
        )

    # -- looking ------------------------------------------------------------

    def look(self) -> None:
        """See what is here, and how each stands. Somebody has come, or come back."""

        self._errands.run(self, self._who_is_here, self._take_in, self._nobody)

    def _who_is_here(self) -> tuple[str, list[Installed]]:
        return self._mac.misplaced, list(self._mac.installed())

    def _take_in(self, seen: tuple[str, list[Installed]]) -> None:
        self.misplaced, here = seen
        self.looked = True
        self._installed = {one.program.id: one for one in here}
        self._standings = {
            name: replace(
                self._standings.get(name, Standing(one.program)), can_connect=not self.misplaced
            )
            for name, one in self._installed.items()
        }
        self._settle(tell=True)
        for name, standing in self._standings.items():
            # Whoever is at the steps goes to and fro. Trying out the helper each time would only
            # give it the chance to fail once and take the steps away.
            if not standing.doing:
                self._ask(name, self._mac.glance if standing.phase == "yours" else self._mac.look)

    def _nobody(self, error: Exception) -> None:
        logger.error("Nobody can say what is installed here", exc_info=error)
        self.looked = True
        self.changed.emit()

    def look_for_extensions(self) -> None:
        """See whether somebody has got on with the steps that are theirs."""

        for name, standing in self._standings.items():
            if standing.phase == "yours":
                self._ask(name, self._mac.glance)

    def _ask(self, name: str, look: Callable[[Installed], Found]) -> None:
        """One question at a time about each of them."""

        if name in self._asking:
            return
        self._asking.add(name)
        begun, one = self._rounds.get(name, 0), self._installed[name]

        def heard(found: Found | None) -> None:
            self._asking.discard(name)
            if self._rounds.get(name, 0) == begun and found is not None:
                self._set(name, found=found)

        def failed(error: Exception) -> None:
            logger.warning("Nobody can say how %s stands: %s", one.program.name, error)
            standing = self._standings.get(name)
            heard(Found(extension=False) if standing is not None and standing.found is None else None)

        self._errands.run(self, lambda: look(one), heard, failed)

    # -- connecting ---------------------------------------------------------

    def connect_to(self, name: str) -> None:
        """All of it that Cortex can do. The rest is in ``steps``."""

        standing = self._standings.get(name)
        if standing is None or standing.doing or not standing.can_connect:
            return
        if standing.phase == "off":
            self.show_page(name)
            return
        self._rounds[name] = self._rounds.get(name, 0) + 1
        self._set(name, doing=True, trouble="", handed_over=False)
        one = self._installed[name]
        self._errands.run(
            self, lambda: self._mac.connect(one),
            lambda folder: self._hand_over(name, folder),
            lambda error: self._give_up(name, error),
        )

    def _hand_over(self, name: str, folder: Path | None) -> None:
        """Cortex's part is done. An editor needs no more; a browser needs its owner."""

        standing = self._standings.get(name)
        if folder is None or standing is None:
            still_the_old_one = standing is not None and standing.heard
            self._set(name, doing=False, handed_over=still_the_old_one, found=Found(extension=True))
        elif standing.found is not None and standing.found.extension:
            self._set(name, doing=False, handed_over=True, page_open=None, found=Found(extension=True))
        else:
            self._folders[name] = folder
            self.show_page(name)

    def show_page(self, name: str) -> None:
        """Bring the browser's page about extensions to the front, with what is to be pasted there."""

        standing = self._standings.get(name)
        if standing is None:
            return
        one = self._installed[name]
        if standing.phase == "off" or (standing.phase == "yours" and standing.is_short):
            # Its address is on the page here as well, if the browser does not come.
            self._errands.run(self, lambda: self._mac.open_page(one), lambda _: None, lambda _: None)
        elif name in self._folders:
            self._copy(str(self._folders[name]))
            self._errands.run(
                self, lambda: self._mac.open_page(one),
                lambda opened: self._go_on(name, opened), lambda _: self._go_on(name, False),
            )

    def _go_on(self, name: str, opened: bool) -> None:
        standing = self._standings.get(name)
        there = standing is not None and standing.found is not None and standing.found.extension
        self._set(name, doing=False, handed_over=True, page_open=opened, found=Found(there))

    def _give_up(self, name: str, error: Exception) -> None:
        if not isinstance(error, CannotConnect):
            logger.error("Connecting %s failed", name, exc_info=error)
        why = str(error) if isinstance(error, CannotConnect) else _UNEXPECTED
        self._set(name, doing=False, trouble=why)

    # -- how it stands ------------------------------------------------------

    def _set(self, name: str, **now: Any) -> None:
        before = self._standings.get(name)
        if before is not None and (after := replace(before, **now)) != before:
            self._standings[name] = after
            self._settle(tell=True)

    def _settle(self, *, tell: bool = False) -> None:
        """Work out who is heard. Whoever is has the extension, and needs nothing more."""

        heard = who_is_heard(self.standings, self._company)
        if heard.others != self.others:
            self.others, tell = heard.others, True
        for name, before in self._standings.items():
            now = replace(before, heard=name in heard.here)
            if now.heard and not before.heard:
                found = Found(True, old=before.is_old)
                now = replace(now, found=found, trouble="", handed_over=False)
            if now != before:
                self._standings[name], tell = now, True
        if tell:
            self.changed.emit()


__all__ = ["Programs"]
