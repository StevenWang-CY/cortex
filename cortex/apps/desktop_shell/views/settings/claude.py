"""Claude: whether it writes, through whom, for how much, how it is asked, and what went to it."""

from __future__ import annotations

from collections.abc import Mapping
from functools import partial
from typing import Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QStackedLayout, QWidget

from cortex.apps.desktop_shell.theme.metrics import SECTION, SNUG
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.notice import Notice
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.views.claude.key import KeyRow, region_of
from cortex.apps.desktop_shell.views.claude.keychain import Drawer
from cortex.apps.desktop_shell.views.claude.model import (
    LACKS,
    LOCKED,
    PROVIDERS,
    READY,
    TERMS,
    Facts,
    Money,
    Provider,
    dollars,
    first_line,
    provider_of,
)
from cortex.apps.desktop_shell.views.claude.request import RequestPage
from cortex.apps.desktop_shell.views.claude.ways import Ways
from cortex.apps.desktop_shell.views.claude.went import WhatWent
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.keyboard import deafen, give_keyboard, is_by_key
from cortex.apps.desktop_shell.views.settings.leaf import Leaf, Setting, one_of
from cortex.apps.desktop_shell.views.settings.store import Store, as_said
from cortex.apps.desktop_shell.views.waiting import Waiting
from cortex.libs.schemas.views import RequestView, WentView

_PATIENCE_MS: Final = 15_000
_LIMITS: Final = (0.5, 1.5, 5.0, 20.0, None)


class ClaudePage(QWidget):
    """While Claude is off, only the switch is there, and what went to it before.

    ``readiness_wanted`` and ``cost_wanted`` ask Cortex, which answers with ``apply_...``. To
    know whether it is ready, it looks once more for a key or a sign-in that was missing.
    ``key_changed``: a key was put into the Keychain just now, or taken out of it. Of a new one
    Cortex asks whether it works. ``went_wanted`` asks what went, with ``True`` after it was
    forgotten. The signals of ``request`` are about a request that somebody reads here.
    """

    readiness_wanted = Signal(str)
    cost_wanted = Signal()
    key_changed = Signal()
    went_wanted = Signal(bool)

    def __init__(self, store: Store, keys: Drawer, *, errands: Errands | None = None) -> None:
        super().__init__()
        self._store = store
        self._keys = keys
        self._errands = errands or Errands(self)
        self._there: bool | None = None
        """A key for whom it goes through is in the Keychain. Nobody needs Cortex to find that out."""
        self._state = self._verdict = ""
        """What Cortex says of itself, and what was said to the key: of ``Facts``."""
        self._money = Money()
        """What Cortex says of that, and of which limit."""
        self._answer = Waiting(self, lost_ms=_PATIENCE_MS)
        self._answer.lost.connect(self._nobody_answers)

        self.leaf = Leaf(aloud=True)
        self.silence = Notice()
        self.silence.acted.connect(self._look)
        self.switch = Switch()
        self.switch.clicked.connect(self._switch_to)
        self.key = KeyRow(keys, self._errands)
        self.key.again_wanted.connect(self._try_again)
        self.key.kept.connect(self._took_key)
        self.key.removed.connect(self._lost_key)
        self.region = region_of(store)
        self.limit = one_of(
            store, "dollars_a_day", "Limit", "In any 24 hours.", question="How much in any 24 hours",
            answers=[(dollars(amount), amount) for amount in _LIMITS], says=dollars,
        )
        self.look_at = Button("Look at one")
        self._a_request = Row(
            "A request", "What Claude would get now, word for word. You decide whether it goes.",
            self.look_at,
        )
        self._through = one_of(
            store, "claude_through", "Through",
            "It receives each request, and has rules of its own for how long it keeps one.",
            question="Through whom Claude is asked",
            answers=[(provider.name, provider.id) for provider in PROVIDERS.values()],
            says=lambda through: provider_of(through).name,
        )
        self.ways = Ways()
        self.ways.taken_back.connect(lambda: store.change("claude_ahead", None))
        self.went = WhatWent()
        self.went.wanted.connect(self.went_wanted)
        self.leaf.add(self.silence, SNUG)
        self.leaf.add(Setting(
            store, "claude", "Let Claude write", "", self.switch,
            lambda on: self.switch.setChecked(bool(on)),
        ), SECTION)
        for part in (self._through, self.region, self.key, self.limit, self._a_request):
            self.leaf.add(part, 0)
        self.leaf.add(self.ways)
        self.leaf.add(self.went)

        self.request = RequestPage(self._remember)
        self.look_at.clicked.connect(lambda: self._show_a_request(example=False))
        self.ways.example_wanted.connect(lambda: self._show_a_request(example=True))
        self.request.changed.connect(self._follow_request)
        self.request.left.connect(self.request.close_request)
        self._stack = QStackedLayout(self)
        self._stack.addWidget(self.leaf)
        self._stack.addWidget(self.request)

        self._about, self._limit = self._what_it_is_about, store.now.dollars_a_day
        self.leaf.back.connect(self._look)
        self.destroyed.connect(store.listen(self._follow))
        self._follow()

    def _switch_to(self, on: bool) -> None:
        if on:
            self._store.change("claude_terms", TERMS)
        self._store.change("claude", on)

    # -- how things stand ---------------------------------------------------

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
        if not self._store.running or self._state == LOCKED:
            # Before Cortex has said how the settings are, a change still waits, and the question
            # would be there before it. And of a Keychain that is locked macOS asks for the password,
            # in a window of its own. Whoever closes that one comes back here, and would find the
            # next one before them.
            return
        self.silence.clear()
        self._answer.begin()
        self.readiness_wanted.emit(now.claude_through)
        self.cost_wanted.emit()

    def _try_again(self) -> None:
        self._state = ""
        self._follow()
        self._look()

    def _found(self, provider: Provider, there: bool) -> None:
        if provider is provider_of(self._store.now.claude_through):
            self._there, self._verdict = there, self._verdict if there else ""
            self._follow()

    def _nobody_answers(self) -> None:
        self.silence.tell("Cortex didn’t answer.", "Try again")

    def apply_readiness(self, through: str, ok: bool, why_not: str = "", key: str = "") -> None:
        """Whether Claude could be asked now. Cortex sends nothing to find out. ``key`` is what
        whoever that is for has said to it last, if they were asked anything with it."""

        if through != self._store.value("claude_through"):
            return
        self._answer.end()
        self.silence.clear()
        # Switched off is no answer to the question whether there is a key.
        self._state = READY if ok else why_not if why_not in LACKS else ""
        self._verdict = key
        self._follow()

    def apply_spent(self, spent: float, limit: float | None, fits: bool) -> None:
        """What Claude has cost in the last 24 hours, in dollars, the limit that Cortex goes by,
        and whether one more request would still find room below it."""

        self._money = Money(spent, limit, fits)
        self._follow()

    def apply_went(self, went: WentView | None) -> None:
        """What went to it, or ``None`` if nobody has said."""

        self.went.apply(went)
        self._follow()

    # -- the key ------------------------------------------------------------

    def _took_key(self, through: str) -> None:
        """It is there. Cortex may still say that it cannot use it."""

        if through == self._store.now.claude_through:
            self._there, self._state, self._verdict = True, READY, ""
        self._follow()
        self.key_changed.emit()
        self._look()

    def _lost_key(self, through: str) -> None:
        """Without its key Claude is off, also for a Cortex that still remembers the key. If it
        goes through somebody else by now, nothing is lost."""

        if through == self._store.now.claude_through:
            self._there, self._state, self._verdict = False, "", ""
            self._store.change("claude", False)
        self._follow()
        self.key_changed.emit()

    # -- a request ----------------------------------------------------------

    def _remember(self, kinds: Mapping[str, bool]) -> None:
        """What somebody lets go along with this one goes along with the next, too."""

        self._store.change("claude_kinds", dict(kinds))

    def _show_a_request(self, *, example: bool) -> None:
        self._store.put_away()
        self.request.begin(self._store.now.claude_kinds, example=example)

    def apply_request(self, view: RequestView) -> None:
        self.request.apply(view)

    def _follow_request(self) -> None:
        asked = self.request.asking
        for button, example in ((self.look_at, False), (self.ways.example, True)):
            waits = asked.waits == "to read" and not self.request.is_open and asked.example is example
            button.set_busy(waits, "One moment…")
        wanted = self.request if self.request.is_open else self.leaf
        if self._stack.currentWidget() is wanted:
            return
        at = self.window().focusWidget()
        held, by_key = at is not None and self.isAncestorOf(at), is_by_key(at)
        self._stack.setCurrentWidget(wanted)
        if wanted is self.leaf:
            # Something may have gone from there.
            self.went_wanted.emit(False)
        if not held:
            return
        if wanted is self.request:
            self.request.take_keyboard(by_key=by_key)
            return
        ahead = self._store.now.claude_ahead is not None
        to = (self.ways.back if ahead else self.ways.example) if asked.example else self.look_at
        give_keyboard(to, by_key=by_key)
        deafen(to)

    # -- showing ------------------------------------------------------------

    def _follow(self) -> None:
        now, about = self._store.now, self._what_it_is_about
        if about != self._about:
            if about[1] != self._about[1]:
                self._there = None
            if about[1:3] != self._about[1:3]:
                self._verdict = ""
            self._about, self._state = about, ""
            self._answer.end()
            self.silence.clear()
            if self.isVisible():
                self._look()
        self._ask_about_another_limit()
        provider = provider_of(now.claude_through)
        # What fits below one limit says nothing about another.
        fits = self._money.fits if self._money.limit == now.dollars_a_day else None
        money = Money(self._money.spent, now.dollars_a_day, fits)
        ahead = now.claude_ahead is not None
        facts = Facts(now.claude, provider, self._there, self._state, self._verdict, money, ahead)
        line, meaning = first_line(facts)
        self.leaf.first_line.tell(line)
        self.leaf.about.setText(meaning)
        self.key.show_key(provider, self._there, self._state, self._verdict)
        self.limit.set_help(money.line)
        self.ways.tell(
            ahead=ahead, note=self._store.note("claude_ahead"),
            why_not=as_said(self._store.why_not("claude_ahead")),
            asked_for=self._store.was_refused("claude_ahead"),
        )
        for part in (self._through, self.key, self.limit):
            self.leaf.have(part, now.claude)
        self.leaf.have(self.region, now.claude and provider.id == "bedrock")
        can_be_asked = now.claude and self._store.running is not False
        opens = self._state not in LACKS and self._verdict != "refused"
        self.leaf.have(self._a_request, can_be_asked and opens)
        self.leaf.have(self.ways, now.claude and (ahead or (can_be_asked and opens)))
        self.leaf.have(self.went, now.claude or not self.went.is_empty)
        if not can_be_asked:
            self.request.withdraw()
        elif self._store.was_refused("claude_ahead") and self.request.asking.example:
            # The example was not there any more. Why stands beside the button that shows another.
            self.request.close_request()

    def _ask_about_another_limit(self) -> None:
        now = self._store.now
        another, self._limit = now.dollars_a_day != self._limit, now.dollars_a_day
        if another and now.claude and self._store.running is not False and self.isVisible():
            self.cost_wanted.emit()


__all__ = ["ClaudePage"]
