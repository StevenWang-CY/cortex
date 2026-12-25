"""Claude: how it stands with it, through whom it is asked, what goes along, and what went to it."""

from __future__ import annotations

from functools import partial
from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QStackedLayout, QWidget

from cortex.apps.desktop_shell.theme.metrics import BLOCK, SECTION, SNUG
from cortex.apps.desktop_shell.ui.notice import Notice
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.views.claude.key import KeyRow, region_of
from cortex.apps.desktop_shell.views.claude.keychain import Drawer
from cortex.apps.desktop_shell.views.claude.model import (
    KEYCHAIN_SILENT,
    NOT_GOOD,
    PROVIDERS,
    TERMS,
    Provider,
    dollars,
    provider_of,
)
from cortex.apps.desktop_shell.views.claude.request import RequestPage
from cortex.apps.desktop_shell.views.claude.went import WhatWent
from cortex.apps.desktop_shell.views.claude.what_goes import WhatGoes
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.keyboard import deafen, give_keyboard, is_by_key
from cortex.apps.desktop_shell.views.settings.leaf import TOP, Leaf, Setting, one_of
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import ClaudeView, RequestView, WentView
from cortex.services.llm_engine.client import READY
from cortex.services.presentation.claude import OFF

_PATIENCE_MS: Final = 15_000
"""Cortex looks for a key once more before it answers, and macOS may ask for a password then."""
_LIMITS: Final = (0.5, 1.5, 5.0, 20.0, None)


class ClaudePage(QWidget):
    """While Claude is off, only the switch is there, and what went to it before.

    ``look_wanted`` asks Cortex how it stands, and ``apply`` takes the answer. ``key_changed``: a key
    was put into the Keychain just now, or taken out of it. ``went_wanted`` asks what went, with
    ``True`` to have it forgotten first. What somebody reads here is ``request``, an example, and it
    has signals of its own.
    """

    look_wanted = Signal()
    key_changed = Signal()
    went_wanted = Signal(bool)

    def __init__(self, store: Store, keys: Drawer, *, errands: Errands | None = None) -> None:
        super().__init__()
        self._store = store
        self._keys = keys
        self._errands = errands or Errands(self)
        self._there: bool | None = None
        """A key for whom it goes through is in the Keychain. Nobody needs Cortex to find that out."""
        self._view: ClaudeView | None = None
        """What Cortex has said, as long as it is about what is chosen here."""
        self._answer = Waiting(self, lost_ms=_PATIENCE_MS)
        self._answer.lost.connect(self._nobody_answers)

        self.leaf = Leaf(aloud=True)
        # Once there is a key all of it can be seen at once, and with the usual margin it could not.
        self.leaf.column.setContentsMargins(0, TOP, 0, BLOCK)
        self.silence = Notice()
        self.silence.acted.connect(self._look)
        self.switch = Switch()
        self.switch.clicked.connect(self._switch_to)
        self._through = one_of(
            store, "claude_through", "Through", question="Through whom Claude is asked",
            answers=[(provider.name, provider.id) for provider in PROVIDERS.values()],
            says=lambda through: provider_of(through).name,
        )
        self.region = region_of(store)
        self.key = KeyRow(keys, self._errands)
        self.key.again_wanted.connect(self._try_again)
        self.key.kept.connect(self._took_key)
        self.key.removed.connect(self._lost_key)
        self.limit = one_of(
            store, "dollars_a_day", "Limit", "In any 24 hours.", question="How much in any 24 hours",
            answers=[(dollars(amount), amount) for amount in _LIMITS], says=dollars,
        )
        self.went = WhatWent()
        self.went.wanted.connect(self.went_wanted)
        self.went.left.connect(lambda: self._go_to(self.leaf))
        self.what_goes = WhatGoes(store)
        self.what_goes.example_wanted.connect(self._read_an_example)
        self.what_goes.went_wanted.connect(lambda: self._go_to(self.went))
        self.leaf.add(self.silence, SNUG)
        self.leaf.add(Setting(
            store, "claude", "Let Claude write", "", self.switch,
            lambda on: self.switch.setChecked(bool(on)),
        ), SECTION)
        for part in (self._through, self.region, self.key, self.limit):
            self.leaf.add(part, 0)
        self.leaf.add(self.what_goes, BLOCK)

        self.request = RequestPage(store)
        self.request.changed.connect(self._follow_request)
        self.request.left.connect(self.request.close_request)
        self._stack = QStackedLayout(self)
        for page in (self.leaf, self.request, self.went):
            self._stack.addWidget(page)

        self._about = self._what_it_is_about
        self._others = False
        """Others can see this screen."""
        self.leaf.back.connect(self._look)
        self.went.page.back.connect(lambda: self.went_wanted.emit(False))
        self.destroyed.connect(store.listen(self._follow))
        self._follow()

    def _switch_to(self, on: bool) -> None:
        if on:
            self._store.change("claude_terms", TERMS)
        self._store.change("claude", on)

    # -- how it stands ------------------------------------------------------

    @property
    def _what_it_is_about(self) -> tuple[object, ...]:
        """When this changes, all that is known here is about something else."""

        now = self._store.now
        return now.claude, now.claude_through, now.bedrock_region, self._store.running

    def _look(self) -> None:
        """Somebody has come, or come back. They may have signed in elsewhere meanwhile."""

        now = self._store.now
        if self._store.running is not False:
            self.went_wanted.emit(False)
        if not now.claude:
            return
        provider = provider_of(now.claude_through)
        if provider.takes_a_key:
            self._errands.run(
                self, partial(self._keys.there, provider), partial(self._found, provider),
                lambda _: self._found(provider, False),
            )
        if not self._store.running or self._state == KEYCHAIN_SILENT:
            # Before Cortex has said how the settings are, a change still waits, and the question
            # would be there before it. And of a Keychain that is locked macOS asks for the password,
            # in a window of its own. Whoever closes that one comes back here, and would find the
            # next one before them.
            return
        self.silence.clear()
        self._answer.begin()
        self.look_wanted.emit()

    @property
    def _state(self) -> str:
        return self._view.state if self._view is not None else ""

    def _try_again(self) -> None:
        self._view = None
        self._follow()
        self._look()

    def _found(self, provider: Provider, there: bool) -> None:
        if provider is provider_of(self._store.now.claude_through):
            self._there = there
            self._follow()

    def _nobody_answers(self) -> None:
        self.silence.tell("Cortex didn’t answer.", "Try again")

    def apply(self, view: ClaudeView) -> None:
        """How it stands with it. Cortex says so by itself, too, when something else is to be said."""

        if view.through != self._store.now.claude_through:
            return
        self._answer.end()
        self.silence.clear()
        self._view = view
        self._follow()

    # -- the key ------------------------------------------------------------

    def _took_key(self, through: str) -> None:
        if through == self._store.now.claude_through:
            self._there, self._view = True, None
        self._follow()
        self.key_changed.emit()
        self._look()

    def _lost_key(self, through: str) -> None:
        """Without its key Claude is off, also for a Cortex that still remembers the key. If it
        goes through somebody else by now, nothing is lost."""

        if through == self._store.now.claude_through:
            self._there, self._view = False, None
            self._store.change("claude", False)
        self._follow()
        self.key_changed.emit()

    # -- an example ---------------------------------------------------------

    def _read_an_example(self) -> None:
        self._store.put_away()
        self.request.show_one()

    def apply_request(self, view: RequestView) -> None:
        self.request.apply(view)

    def _follow_request(self) -> None:
        waits, reads = self.request.asking.waits == "to read", self.request.is_open
        self.what_goes.example.set_busy(waits and not reads, "One moment…")
        if reads:
            self._go_to(self.request)
        elif self._stack.currentWidget() is self.request:
            self._go_to(self.leaf)

    # -- what went ----------------------------------------------------------

    def apply_went(self, went: WentView | None) -> None:
        """What went to it, or ``None`` if nobody has said."""

        self.what_goes.apply_went(went)
        if went is not None:
            self.went.apply(went)
        self._follow()

    def apply_others(self, there: bool) -> None:
        """Others can see this screen, or cannot any more. What may stand here then only Cortex says,
        so it is asked anew."""

        if there is not self._others:
            self._others = there
            self.went_wanted.emit(False)

    # -- showing ------------------------------------------------------------

    def _go_to(self, page: Leaf | RequestPage | WhatWent) -> None:
        """With the keyboard, if somebody has it here."""

        if self._stack.currentWidget() is page:
            return
        came_from, at = self._stack.currentWidget(), self.window().focusWidget()
        held, by_key = at is not None and self.isAncestorOf(at), is_by_key(at)
        self._stack.setCurrentWidget(page)
        if not held:
            return
        if not isinstance(page, Leaf):
            page.take_keyboard(by_key=by_key)
            return
        to: QWidget = self.what_goes.example if came_from is self.request else self.what_goes.read
        if not to.isVisibleTo(self):
            to = self.leaf.first_line
        give_keyboard(to, by_key=by_key)
        deafen(to)

    def _follow(self) -> None:
        store, now, about = self._store, self._store.now, self._what_it_is_about
        if about != self._about:
            if about[1] != self._about[1]:
                self._there = None
            self._about, self._view = about, None
            self._answer.end()
            self.silence.clear()
            if self.isVisible():
                self._look()
        provider, view = provider_of(now.claude_through), self._view
        came = view.came if view is not None else ""
        line, meaning = ("Claude is switched on.", "") if now.claude else OFF
        if now.claude and view is not None:
            line, meaning = view.title, view.text
        self.leaf.first_line.tell(line)
        self.leaf.about.setText(meaning)
        self.key.show_key(provider, self._there, self._state, came)
        self.limit.set_help(view.limit if view is not None else "In any 24 hours.")
        self.what_goes.follow()
        can_be_asked = now.claude and store.running is not False
        opens = self._state in ("", READY) and came not in NOT_GOOD
        asks = now.claude and (now.claude_ahead is not None or (can_be_asked and opens))
        goes = self.what_goes
        there: dict[QWidget, bool] = {
            **dict.fromkeys((self._through, self.key, self.limit), now.claude),
            self.region: now.claude and provider.id == "bedrock",
            **dict.fromkeys((goes.code, goes.shown, goes.ahead), asks),
        }
        for part, shown in there.items():
            self.leaf.have(part, shown)
        self.leaf.have(self.what_goes, now.claude or bool(self.went.rows))
        if not can_be_asked or store.was_refused("claude_ahead"):
            # The example was not there any more. Why stands beside the button that shows another.
            self.request.close_request()


__all__ = ["ClaudePage"]
