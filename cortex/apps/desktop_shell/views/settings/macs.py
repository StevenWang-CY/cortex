"""Your Macs: which they are, what they share, and how one more comes in."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.qt_calls import called_by_qt
from cortex.apps.desktop_shell.theme.metrics import BLOCK, SECTION, SNUG
from cortex.apps.desktop_shell.ui.arrange import Column
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.views.keyboard import hand_on, is_by_key
from cortex.apps.desktop_shell.views.now import Away
from cortex.apps.desktop_shell.views.remedies import Remedies
from cortex.apps.desktop_shell.views.settings import linking
from cortex.apps.desktop_shell.views.settings.beginning import Beginning
from cortex.apps.desktop_shell.views.settings.leaf import WAITS, Leaf, Reason
from cortex.apps.desktop_shell.views.settings.linking import MacsPress
from cortex.apps.desktop_shell.views.settings.mac_row import MacRow
from cortex.apps.desktop_shell.views.settings.macs_model import Heard
from cortex.apps.desktop_shell.views.settings.macs_parts import (
    Code,
    Holder,
    LastQuestion,
    Line,
    Sharing,
    Switched,
    Trouble,
)
from cortex.apps.desktop_shell.views.settings.macs_sight import (
    Doing,
    Sight,
    begun,
    said_above,
    stand,
)
from cortex.apps.desktop_shell.views.settings.store import MOMENT, NOT_TAKEN, Store, as_said
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import MacsView
from cortex.services.presentation.words import Calendar

_PATIENCE_MS: Final = 20_000
"""For what has to go to the relay, or to another Mac. Everything else is answered at once."""
_NO_ANSWER: Final = "Cortex has not answered. Nothing may have changed; try once more."


class MacsPage(Leaf):
    """Draws a ``MacsView`` and says what was pressed: ``pressed`` brings one of ``MacsPress``.

    A press waits for the document that shows it. If there will be none, whoever carries the
    press says ``refuse``. ``page_wanted`` is an address to open in the browser.

    While Cortex is not running, only the names of the Macs are there.
    """

    pressed = Signal(object)
    page_wanted = Signal(str)

    def __init__(self, store: Store, *, calendar: Callable[[], Calendar]) -> None:
        super().__init__(MOMENT, aloud=True)
        self._store = store
        self._away: Away | None = None
        self._heard = Heard()
        self._waits: dict[str, Waiting] = {}
        self.rows: list[MacRow] = []

        self.remedies = Remedies(main=True)
        self.trouble = Trouble()
        self.door = Line(Button("Let it in", "main"), Button("Turn it away"))
        self.code = Code(calendar)
        self.waiting = Line(Button("Stop waiting"))
        self.beginning = Beginning(self.first_line)
        self._by_the_trouble, self._by_the_list = Holder(), Holder()
        self._list = QWidget()
        self._listed = Column(self._list)
        self.sharing = Sharing()
        self.apart = Switched(
            "Go on suggesting while the others can’t be reached",
            "At most once an hour. When this is off, Cortex waits until they can.",
        )
        self.leaving = LastQuestion(
            "Stop linking this Mac",
            "Stop linking this Mac? What it has stays here. The others get a new key.",
            "Stop linking",
        )
        for part, gap in (
            (self.remedies, BLOCK), (self.trouble, BLOCK), (self.door, BLOCK), (self.code, BLOCK),
            (self.waiting, SNUG), (self._by_the_trouble, BLOCK), (self._list, 26),
            (self._by_the_list, BLOCK), (self.sharing, SECTION), (self.apart, 26), (self.leaving, 26),
        ):
            self.add(part, gap)
            self.have(part, False)
        self._connect()
        self.destroyed.connect(store.listen(self._follow))
        self._follow()

    def _connect(self) -> None:
        let_in, turn_away = self.door.buttons
        self.remedies.wanted.connect(self.remedy_wanted)
        self.trouble.acted.connect(self._help)
        let_in.clicked.connect(lambda: self._press(linking.LetIn(True)))
        turn_away.clicked.connect(lambda: self._press(linking.LetIn(False)))
        self.code.hidden.connect(lambda: self._press(linking.HideCode()))
        self.waiting.buttons[0].clicked.connect(lambda: self._press(linking.StopWaiting()))
        self.beginning.pressed.connect(self._press)
        self.beginning.wanted.connect(self.begin)
        self.beginning.page_wanted.connect(self.page_wanted)
        self.sharing.switched.connect(lambda what, on: self._press(linking.Share(what, on)))
        self.apart.control.clicked.connect(lambda on: self._press(linking.SpeakApart(on)))
        self.leaving.agreed.connect(lambda: self._press(linking.Leave()))

    # -- what comes ---------------------------------------------------------

    def apply(self, view: MacsView, *, anew: bool = False) -> None:
        """Show it. An older one is ignored, unless Cortex has been started ``anew``."""

        if self._heard.hear(view, anew=anew):
            self._draw()

    def refuse(self, why: str, press: MacsPress | None = None) -> None:
        """``press`` came to nothing, or without one whatever still waits. It is said where it was
        pressed."""

        self._heard.refuse(as_said(why), press)
        self._draw()

    def _follow(self) -> None:
        """Whether Cortex is there at all."""

        away = self._store.away
        if away != self._away:
            self._away = away
            if away is not None:
                self._heard.lose()
            self._draw()

    @called_by_qt
    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        super().hideEvent(event)
        if not event.spontaneous():
            self._heard.put_away()
            self._draw()

    # -- pressing -----------------------------------------------------------

    def _press(self, press: MacsPress) -> None:
        about = self._heard.press(press)
        if about not in self._waits:
            quick = isinstance(press, linking.Share | linking.SpeakApart | linking.Rename)
            self._waits[about] = Waiting(self, lost_ms=0 if quick else _PATIENCE_MS)
            self._waits[about].lost.connect(lambda: self._give_up(about, NOT_TAKEN if quick else _NO_ANSWER))
        self._waits[about].begin()
        self._draw()
        self.pressed.emit(press)

    def _give_up(self, about: str, why: str) -> None:
        press = self._heard.waits_for(about)
        if press is not None:
            self.refuse(why, press)

    def _help(self) -> None:
        """What the document has offered against a trouble. Some of it is done on this page."""

        view = self._heard.shown()
        match view.trouble.act if view is not None and view.trouble is not None else None:
            case None:
                return
            case "door_key":
                self.begin("giving the key")
            case "link_again":
                self.begin("again")
            case "leave":
                self.leaving.ask.open()
            case "retry" as act:
                self._press(linking.Help(act))
            case act:
                # It is done outside of Cortex, so no document will follow from it.
                self.pressed.emit(linking.Help(act))

    def begin(self, doing: Doing) -> None:
        """What somebody would like to do next, or nothing any more."""

        by_key = is_by_key(self.window().focusWidget())
        self._heard.begin(doing)
        self._draw()
        self.beginning.take_keyboard(by_key=by_key)

    # -- drawing ------------------------------------------------------------

    def _draw(self) -> None:
        away, view = self._away, self._heard.shown()
        remedies = away.remedies if away is not None else ()
        if away is not None or view is None:
            sight = Sight(away.title, away.text) if away is not None else Sight(MOMENT)
        else:
            sight = stand(view, self._heard.doing)
        self.first_line.tell(sight.first_line)
        self.about.setText(sight.about)
        if view is not None:
            self._draw_macs(view, bare=away is not None)
            self._draw_blocks(view, sight)
            self.sharing.apply(view, linked=sight.linked)
            self.apart.control.setChecked(view.speaks_apart)
        self._keep_still()
        for part, there in (
            (self.remedies, bool(remedies)), (self.trouble, "trouble" in sight.blocks),
            (self.door, "door" in sight.blocks), (self.code, "code" in sight.blocks),
            (self.waiting, "waiting" in sight.blocks), (self._list, view is not None),
            (self.sharing, sight.sharing), (self.apart, sight.linked), (self.leaving, sight.linked),
        ):
            self.have(part, there)
        self.remedies.offer(remedies)
        for about, why in self._whys().items():
            why.give(self._heard.why_not(about))

    def _draw_macs(self, view: MacsView, *, bare: bool) -> None:
        """A row stays as long as it can, so that nobody loses a question they have opened."""

        alone = len(view.macs) < 2
        before, self.rows = {row.id: row for row in self.rows}, []
        for mac in view.macs:
            row = before.get(mac.id)
            if row is not None and row.fits(mac, alone=alone, bare=bare):
                del before[mac.id]
            else:
                row = self._new_row(mac.id, MacRow(mac, alone=alone, bare=bare))
            row.tell(mac, waits=self._heard.waits_for(_about(row)) is not None)
            self.rows.append(row)
        for gone in before.values():
            hand_on(gone, self.first_line)
            gone.hide()
            gone.deleteLater()
        self._listed.set_parts(self.rows)

    def _new_row(self, mac: str, row: MacRow) -> MacRow:
        row.renamed.connect(lambda name: self._press(linking.Rename(name)))
        row.unlinked.connect(lambda: self._press(linking.Unlink(mac)))
        return row

    def _draw_blocks(self, view: MacsView, sight: Sight) -> None:
        if view.trouble is not None:
            words = ("", "") if said_above(view) else (view.trouble.title, view.trouble.text)
            self.trouble.tell(*words, (view.trouble.label if sight.main == "trouble" else None) or "")
        if view.invitation is not None:
            self.code.tell(view.relay, view.invitation)
        there = bool({"form", "begin"} & sight.blocks)
        place, other = self._by_the_trouble, self._by_the_list
        if not self._heard.under_the_trouble:
            place, other = other, place
        self.beginning.show_begun(begun(sight, self._heard.doing), view.relay)
        if self.beginning.parentWidget() is not place:
            hand_on(self.beginning, self.first_line)
            place.take(self.beginning)
        self.beginning.tell(
            waits=self._heard.waits_for("beginning") is not None, why=self._heard.why_not("beginning")
        )
        self.have(place, there)
        self.have(other, False)

    def _keep_still(self) -> None:
        """What was pressed says that it waits, and what cannot be pressed meanwhile keeps still."""

        waits = self._heard.waits_for
        for about, waiting in self._waits.items():
            if waits(about) is None:
                waiting.end()
        answer = waits("door")
        for button, yes in zip(self.door.buttons, (True, False), strict=True):
            button.set_busy(answer is not None, WAITS if answer == linking.LetIn(yes) else "")
        for button, about in (
            (self.trouble.button, "trouble"), (self.code.hide_it, "code"),
            (self.waiting.buttons[0], "waiting"), (self.leaving.ask.button, "leaving"),
        ):
            button.set_busy(waits(about) is not None, WAITS)

    def _whys(self) -> Mapping[str, Reason]:
        """Where it is said why something came to nothing: in the place where it was pressed."""

        return {
            "trouble": self.trouble.why, "door": self.door.why, "code": self.code.why,
            "waiting": self.waiting.why, "apart": self.apart.trouble, "leaving": self.leaving.why,
            **{what: row.trouble for what, row in self.sharing.rows.items()},
            **{_about(row): row.why for row in self.rows},
        }


def _about(row: MacRow) -> str:
    return "name" if row.rename is not None else f"mac {row.id}"


__all__ = ["MacsPage"]
