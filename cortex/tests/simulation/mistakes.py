"""Mistakes a careful person could make in the link, one at a time.

A simulation that never fails proves little. Each entry here puts one classic
mistake back into the real code; the laboratory must then find a promise that
breaks. They double as an explanation of why the code is the way it is.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Any
from unittest.mock import patch

from cortex.link.floor import Floor
from cortex.link.membership import Membership
from cortex.link.node import Node
from cortex.link.outcome import Instant, Outcome
from cortex.link.purse import Purse
from cortex.link.relay import Refused, Relay
from cortex.tests.link import test_linked_macs as scenes
from cortex.tests.simulation import macs

Mistake = Callable[[], Any]


def _asleep_time_not_counted() -> Any:
    """Measure the grant with ``time.monotonic()``, which stops with the lid."""

    def instant(self: macs.LinkStory, name: str) -> Instant:
        machine = self.world.machines[name]
        now = self.world.now
        return Instant(macs.EPOCH + machine.wall(now), machine.awake(now))

    return patch.object(macs.LinkStory, "_instant", instant)


def _grant_counted_from_arrival() -> Any:
    """Start counting when the answer is read, not when the question was sent."""

    real = Floor.hear

    def hear(self: Floor, message: dict[str, Any], steady_ms: int) -> None:
        for number in self._asked:
            self._asked[number] = steady_ms
        real(self, message, steady_ms)

    return patch.object(Floor, "hear", hear)


def _grant_nobody_asked_for() -> Any:
    """Believe a grant that answers no request."""

    real = Floor.hear

    def hear(self: Floor, message: dict[str, Any], steady_ms: int) -> None:
        if message.get("n") is None and message["holder"] == self.mac:
            self._asked[-1] = steady_ms
            message = {**message, "n": -1}
        real(self, message, steady_ms)

    return patch.object(Floor, "hear", hear)


def _answers_from_before_the_yield() -> Any:
    """Accept answers to requests sent before stepping back."""

    def give_up(self: Floor, steady_ms: int, token: int | None = None) -> dict[str, Any] | None:
        if self.holder != self.mac and token is None:
            return None
        self.token = self.token if token is None else token
        self.holder, self._good_until = None, 0
        self._last_ask = self._stepped_back = steady_ms
        return {"op": "yield", "token": self.token}

    return patch.object(Floor, "give_up", give_up)


def _snatching_the_floor_back() -> Any:
    """Ask whenever nobody seems to hold the floor, whatever the message was."""

    real = Node._on_floor

    def on_floor(self: Node, message: Any, now: Instant, out: Any) -> None:
        real(self, message, now, out)
        idle = now.steady_ms - self._last_touch
        if self.floor.holder is None and idle < 15_000:
            out.send.append(self.floor.ask(idle, now.steady_ms))

    return patch.object(Node, "_on_floor", on_floor)


def _deaf_after_a_restart() -> Any:
    """Step back only from a grant this very process was given."""

    real = Node._on_please_yield

    def on_please_yield(self: Node, message: Any, now: Instant, out: Any) -> None:
        if self.floor.holder == self.mac:
            real(self, message, now, out)

    return patch.object(Node, "_on_please_yield", on_please_yield)


def _no_fence_at_the_head() -> Any:
    """Let any linked Mac overwrite where the person left off."""

    real = Relay._put_head

    def put_head(
        self: Relay, line: str, mac: str, message: dict[str, Any], now: int, out: Any
    ) -> None:
        floor = self._floor
        try:
            self._floor = {**floor, "holder": mac, "token": message["token"]}
            real(self, line, mac, message, now, out)
        finally:
            self._floor = floor

    return patch.object(Relay, "_put_head", put_head)


def _spent_shares_forgotten() -> Any:
    """Free a lowered share at once, although it was just used."""

    real = Relay._ask_share

    def ask(self: Relay, line: str, mac: str, message: dict[str, Any], now: int, out: Any) -> None:
        real(self, line, mac, {**message, "used": []}, now, out)

    return patch.object(Relay, "_ask_share", ask)


def _share_raised_before_the_answer() -> Any:
    """Use the larger share while still asking for it."""

    real = Purse.ask

    def ask(self: Purse, want: int, whole: int, hold_ms: int, steady_ms: int) -> dict[str, Any]:
        request = real(self, want, whole, hold_ms, steady_ms)
        self.units = want
        return request

    return patch.object(Purse, "ask", ask)


def _speaking_before_writing_it_down() -> Any:
    """Forget to keep the purse before interrupting."""

    real = Node.speak

    def speak(self: Node, kind: str, now: Instant) -> tuple[Any, Outcome]:
        verdict, out = real(self, kind, now)
        out.keep.pop("purses", None)
        return verdict, out

    return patch.object(Node, "speak", speak)


def _resume_lifts_everything() -> Any:
    """Let the latest word win, as a plain register would."""

    from cortex.link.shared import Shared

    real = Shared.merge

    def merge(self: Shared, other: Shared) -> Shared:
        merged = real(self, other)
        if other.lifted and not other.pauses:
            return real(merged, Shared(lifted=dict.fromkeys(merged.pauses, 0)))
        return merged

    return patch.object(Shared, "merge", merge)


def _two_answers_at_once() -> Any:
    """Grant the floor to whoever asks, while somebody still holds it."""

    real = Relay._ask_floor

    def ask(self: Relay, line: str, mac: str, message: dict[str, Any], now: int, out: Any) -> None:
        if self._floor["holder"] not in (None, mac) and message["idle_ms"] < 1_000:
            self._floor["until"] = 0
        real(self, line, mac, message, now, out)

    return patch.object(Relay, "_ask_floor", ask)


def _free_floor_after_goodbye() -> Any:
    """Free the floor of a Mac that was shut out, although it may not know yet."""

    real = Relay._say_goodbye

    def say_goodbye(self: Relay, gone: str, out: Any) -> None:
        real(self, gone, out)
        self._floor["until"] = 0

    return patch.object(Relay, "_say_goodbye", say_goodbye)


def _words_of_the_gone_do_not_count() -> Any:
    """Forget the card of a Mac together with its place in the roster."""

    real = Membership._adopt

    def adopt(self: Membership, roster: Any, out: Any) -> None:
        real(self, roster, out)
        self._replica.cards = roster.cards

    return patch.object(Membership, "_adopt", adopt)


def _no_end_to_a_log() -> Any:
    """Go on reading in the name of a Mac that was shut out."""

    real = Membership._adopt

    def adopt(self: Membership, roster: Any, out: Any) -> None:
        real(self, roster, out)
        self._replica.ended = {}

    return patch.object(Membership, "_adopt", adopt)


ONE_VOICE = {"one voice at a time"}
LIMIT = {"the limit holds"}

FOUND_BY_LUCK: dict[str, tuple[Mistake, set[str]]] = {
    "a grant counts from when it arrives, not from when it was asked for": (_grant_counted_from_arrival, ONE_VOICE),
    "a grant nobody asked for is believed": (_grant_nobody_asked_for, ONE_VOICE),
    "the relay says yes to two at once": (_two_answers_at_once, ONE_VOICE),
    "a new process ignores what the last one was given": (
        _deaf_after_a_restart, {"the floor follows the person"},
    ),
    "a Mac uses a larger share while it is still asking for it": (_share_raised_before_the_answer, LIMIT),
    "it speaks first and writes it down afterwards": (_speaking_before_writing_it_down, LIMIT),
    "a resume lifts every pause, seen or not": (
        _resume_lifts_everything, {"a pause nobody lifted stands", "everyone agrees"},
    ),
}
"""With the promises that random stories see broken, usually within seconds."""

FOUND_BY_A_SCENE: dict[str, tuple[Mistake, Callable[[], None]]] = {
    "time asleep is not counted": (
        _asleep_time_not_counted, scenes.test_a_mac_that_wakes_up_does_not_go_on_where_it_stopped,
    ),
    "an answer from before stepping back still counts": (
        _answers_from_before_the_yield,
        scenes.test_an_answer_from_before_stepping_back_changes_nothing,
    ),
    "whoever steps back asks again at once": (
        _snatching_the_floor_back,
        partial(scenes.test_two_macs_that_want_a_free_floor_settle_it_quickly, "mac1"),
    ),
    "any Mac may say where the person left off": (
        _no_fence_at_the_head,
        scenes.test_only_the_mac_in_use_may_say_where_the_person_left_off,
    ),
    "what was used is forgotten together with the share": (
        _spent_shares_forgotten, scenes.test_closing_the_lid_gives_everything_back_at_once,
    ),
    "the floor of a Mac that was unlinked is given away at once": (
        _free_floor_after_goodbye, scenes.test_somebody_shut_out_while_speaking_is_waited_for,
    ),
    "what a Mac wrote is dropped when it is unlinked": (
        _words_of_the_gone_do_not_count, scenes.test_what_a_mac_wrote_while_it_belonged_still_counts,
    ),
    "a lost Mac can go on writing": (
        _no_end_to_a_log, scenes.test_nothing_counts_that_was_written_in_its_name_afterwards,
    ),
}
"""These need several rare things in a row, so a scene in ``tests/link`` sets them up."""

__all__ = ["FOUND_BY_A_SCENE", "FOUND_BY_LUCK", "Refused"]
