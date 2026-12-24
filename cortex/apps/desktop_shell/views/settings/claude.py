"""Claude: whether it writes, through whom, with which key, for how much, and one request."""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from functools import partial
from typing import Any, Final

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QStackedLayout, QWidget

from cortex.apps.desktop_shell.theme.metrics import SECTION, SNUG
from cortex.apps.desktop_shell.ui.button import Button
from cortex.apps.desktop_shell.ui.notice import Notice
from cortex.apps.desktop_shell.ui.rows import Row
from cortex.apps.desktop_shell.ui.switch import Switch
from cortex.apps.desktop_shell.views.claude.key import KeyRow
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
from cortex.apps.desktop_shell.views.claude.request import RequestView
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.apps.desktop_shell.views.keyboard import deafen, give_keyboard, is_by_key
from cortex.apps.desktop_shell.views.settings.leaf import Leaf, Setting, one_of
from cortex.apps.desktop_shell.views.settings.store import Store
from cortex.apps.desktop_shell.views.waiting import Waiting

_PATIENCE_MS: Final = 15_000
_LIMITS: Final = (0.5, 1.5, 5.0, 20.0, None)


class ClaudePage(QWidget):
    """While Claude is off, only the switch is there: nothing else would change anything.

    ``readiness_wanted`` and ``cost_wanted`` ask Cortex, which answers with ``apply_...``. To
    know whether it is ready, it looks once more for a key or a sign-in that was missing.
    ``key_changed``: a key was put into the Keychain just now, or taken out of it. Of a new one
    Cortex asks whether it works. The signals about a request are those of
    ``ContextPrivacyController``, and so are the payloads that come back.
    ``kept`` outlives the app; it holds the kinds of things that somebody lets go along.
    """

    readiness_wanted = Signal(str)
    cost_wanted = Signal()
    key_changed = Signal()
    preview_requested = Signal(dict)
    confirmation_requested = Signal(str, str)
    cancellation_requested = Signal(str)

    def __init__(
        self, store: Store, keys: Drawer, kept: MutableMapping[str, Any], *,
        errands: Errands | None = None,
    ) -> None:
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
        self.limit = one_of(
            store, "dollars_a_day", "Limit", "In any 24 hours.", question="How much in any 24 hours",
            answers=[(dollars(amount), amount) for amount in _LIMITS], says=dollars,
        )
        self.look_at = Button("Look at one")
        self._a_request = Row(
            "A request", "What Claude would get now, word for word. You decide whether it goes.",
            self.look_at,
        )
        self._if_on: list[QWidget] = [
            one_of(
                store, "claude_through", "Through",
                "It receives each request, and has rules of its own for how long it keeps one.",
                question="Through whom Claude is asked",
                answers=[(provider.name, provider.id) for provider in PROVIDERS.values()],
                says=lambda through: provider_of(through).name,
            ),
            self.key,
            self.limit,
        ]
        self.leaf.add(self.silence, SNUG)
        self.leaf.add(Setting(
            store, "claude", "Let Claude write", "", self.switch,
            lambda on: self.switch.setChecked(bool(on)),
        ), SECTION)
        for part in (*self._if_on, self._a_request):
            self.leaf.add(part, 0)

        self.request = RequestView(kept)
        self.look_at.clicked.connect(self.request.begin)
        self.request.changed.connect(self._follow_request)
        self.request.preview_requested.connect(self.preview_requested)
        self.request.confirmation_requested.connect(self.confirmation_requested)
        self.request.cancellation_requested.connect(self.cancellation_requested)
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

        return self._store.now.claude, self._store.now.claude_through, self._store.running is False

    def _look(self) -> None:
        """Somebody has come, or come back. They may have signed in elsewhere meanwhile."""

        now = self._store.now
        if not now.claude:
            return
        provider = provider_of(now.claude_through)
        if provider.takes_a_key:
            self._errands.run(
                self, partial(self._keys.there, provider), partial(self._found, provider),
                lambda _: self._found(provider, False),
            )
        if self._store.running is False or self._state == LOCKED:
            # Of a Keychain that is locked macOS asks for the password, in a window of its own.
            # Whoever closes that one comes back here, and would find the next one before them.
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
        """Whether Claude could be asked now. Cortex sends nothing to find out. After a new key it
        also says in ``key`` what whoever that is for has said to it."""

        if through != self._store.value("claude_through"):
            return
        self._answer.end()
        self.silence.clear()
        # Switched off is no answer to the question whether there is a key.
        self._state = READY if ok else why_not if why_not in LACKS else ""
        self._verdict = key or self._verdict
        self._follow()

    def apply_spent(self, spent: float, limit: float | None, fits: bool) -> None:
        """What Claude has cost in the last 24 hours, in dollars, the limit that Cortex goes by,
        and whether one more request would still find room below it."""

        self._money = Money(spent, limit, fits)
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

    def apply_preview(self, payload: Mapping[str, Any]) -> None:
        self.request.apply_preview(payload)

    def apply_confirmation(self, payload: Mapping[str, Any]) -> None:
        self.request.apply_confirmation(payload)

    def apply_error(self, payload: Mapping[str, Any]) -> None:
        self.request.apply_error(payload)

    def _follow_request(self) -> None:
        self.look_at.set_busy(self.request.asking.phase == "preparing", "One moment…")
        wanted = self.request if self.request.is_open else self.leaf
        if self._stack.currentWidget() is wanted:
            return
        at = self.window().focusWidget()
        held, by_key = at is not None and self.isAncestorOf(at), is_by_key(at)
        self._stack.setCurrentWidget(wanted)
        if held and wanted is self.request:
            self.request.take_keyboard(by_key=by_key)
        elif held:
            give_keyboard(self.look_at, by_key=by_key)
            deafen(self.look_at)

    # -- showing ------------------------------------------------------------

    def _follow(self) -> None:
        now, about = self._store.now, self._what_it_is_about
        if about != self._about:
            if about[1] != self._about[1]:
                self._there, self._verdict = None, ""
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
        facts = Facts(now.claude, provider, self._there, self._state, self._verdict, money)
        line, meaning = first_line(facts)
        self.leaf.first_line.tell(line)
        self.leaf.about.setText(meaning)
        self.key.show_key(provider, self._there, self._state, self._verdict)
        self.limit.set_help(money.line)
        for part in self._if_on:
            self.leaf.have(part, now.claude)
        can_be_asked = now.claude and self._store.running is not False
        opens = self._state not in LACKS and self._verdict != "refused"
        self.leaf.have(self._a_request, can_be_asked and opens)
        if not can_be_asked:
            self.request.withdraw()

    def _ask_about_another_limit(self) -> None:
        now = self._store.now
        another, self._limit = now.dollars_a_day != self._limit, now.dollars_a_day
        if another and now.claude and self._store.running is not False and self.isVisible():
            self.cost_wanted.emit()


__all__ = ["ClaudePage"]
