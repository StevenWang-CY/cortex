"""Mistakes a careful person could make in the link, one at a time.

A simulation that never fails proves little. Each entry here puts one classic
mistake back into the real code; the laboratory must then find a promise that
breaks. They double as an explanation of why the code is the way it is.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from functools import partial
from typing import Any
from unittest.mock import patch

from cortex.link import node as node_module
from cortex.link import shared as shared_module
from cortex.link.books import Books
from cortex.link.chain import News, Replica
from cortex.link.floor import Floor
from cortex.link.membership import Membership
from cortex.link.node import Node
from cortex.link.outcome import Outcome
from cortex.link.purse import Purse
from cortex.link.relay import Refused, Relay
from cortex.link.shared import DAY_MS, HORIZON_MS, HOUR_MS, Quiet, Shared
from cortex.link.stamps import Daytime, Instant
from cortex.tests.link import test_a_hostile_relay as hostile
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


def _not_now_means_not_here() -> Any:
    """Give the floor back whenever nobody is to be spoken to."""

    return patch.object(Quiet, "is_a_pause", True)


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


def _writing_before_reading() -> Any:
    """Add to this Mac's log although it may not know the end of it."""

    return patch.object(Books, "_may_write", lambda self: self._connected)


def _a_pause_waits_for_the_clocks() -> Any:
    """Hold back everything alike while the clocks disagree."""

    return patch.object(Shared, "urgent", lambda self: (Shared(), self))


def _next_year_is_passed_on() -> Any:
    """Send what was written under a wrong date as it is."""

    return patch.object(Books, "_put_dates_right", lambda self, now, out: None)


def _one_clock_throws_things_away() -> Any:
    """Go by this Mac's clock alone."""

    return patch.object(Daytime, "earliest", lambda self, now: now.wall_ms)


def _summaries_count_for_everybody() -> Any:
    """Merge a summary like any other entry."""

    real = Replica.add

    def add(self: Replica, news: News, *, starts_here: bool = False) -> None:
        real(self, news, starts_here=True)

    return patch.object(Replica, "add", add)


def _summing_up_what_it_cannot_read() -> Any:
    """Forget that parts of some entries were written by a newer Cortex."""

    real = Books.look_after

    def look_after(self: Books, **arguments: Any) -> None:
        self._unread.clear()
        real(self, **arguments)

    return patch.object(Books, "look_after", look_after)


def _hidden_not_erased() -> Any:
    """Keep what is forgotten, and rely on the note that says so."""

    return patch.object(Shared, "heeding", lambda self, notes: self)


def _a_note_counts_for_what_is_there() -> Any:
    """Erase what is known when somebody asks for it, and believe what another Mac tells later."""

    real = Shared.merge

    def merge(self: Shared, other: Shared) -> Shared:
        merged = real(replace(self, forgotten={}), other)
        return replace(merged, forgotten={**self.forgotten, **other.forgotten})

    return patch.object(Shared, "merge", merge)


def _a_note_goes_after_a_month() -> Any:
    """As one about a pause does."""

    return patch.object(shared_module, "OWN_DAYS_MS", HORIZON_MS)


def _what_it_told_since_is_not_looked_at() -> Any:
    """Start over from a summary, and trust what this Mac has written itself."""

    real = Books._mark_what_is_forgotten

    def mark(self: Books, news: News, out: Outcome, *, starts_here: bool = False) -> None:
        with patch.object(Books, "_is_about_something_forgotten", lambda self, news: False):
            real(self, news, out, starts_here=starts_here)

    return patch.object(Books, "_mark_what_is_forgotten", mark)


def _forgotten_only_in_the_state() -> Any:
    """Leave the entries where they are until the next summary is due anyway."""

    return patch.object(Books, "_must_sum_up", lambda self: False)


def _what_waits_is_summed_up() -> Any:
    """Keep what this Mac goes by, instead of what the logs add up to."""

    real = Books._keep_snapshot

    def keep_snapshot(self: Books, out: Outcome) -> None:
        logs, self.replica.state = self.replica.state, self.state
        real(self, out)
        self.replica.state = logs

    return patch.object(Books, "_keep_snapshot", keep_snapshot)


def _its_own_summary_is_as_good() -> Any:
    """Start over with whatever entries of its own are at hand, and count on the rest."""

    real = Books._restart

    def restart(self: Books, entry: Any) -> News | None:
        mine = self.replica.tip(self.replica.mac)
        news = real(self, entry)
        if self._catching_up_to:
            self._catching_up_to = 0
            self.replica.tips[self.replica.mac] = mine
        return news

    return patch.object(Books, "_restart", restart)


def _handing_in_whatever_was_read_back() -> Any:
    """Forget what has gone over this connection already."""

    real = Books._go_on

    def go_on(self: Books, out: Outcome) -> None:
        self._handed_in = 0
        real(self, out)

    return patch.object(Books, "_go_on", go_on)


def _a_page_with_nothing_new_is_the_last() -> Any:
    """Judge by the page alone, not by what was read since the question."""

    real = Books.read

    def read(self: Books, *args: Any) -> None:
        self._asked_after = self.replica.have()
        real(self, *args)

    return patch.object(Books, "read", read)


def _the_greeting_says_nothing_new() -> Any:
    """Drop old entries only when the answer about the summary itself arrives."""

    real = Books._compare

    def compare(self: Books, *args: Any) -> None:
        with patch.object(Books, "_drop_what_is_forgotten", lambda self, now, out: None):
            real(self, *args)

    return patch.object(Books, "_compare", compare)


def _forgetting_up_to_some_wrong_moment() -> Any:
    """Erase by the date that the wish bears, although that may still be put right."""

    real = Books.write

    def write(self: Books, change: Shared, now: Instant, out: Outcome) -> None:
        real(self, change, now, out)
        if change.cleared and self._waiting:
            self._gone_up_to = max(change.cleared.values())
            self._keep_snapshot(out)
            self._gone_up_to = 0

    return patch.object(Books, "write", write)


def _a_backup_is_trusted() -> Any:
    """Keep what a backup had of its own, also when it starts over from a summary."""

    real = Books._mark_what_is_forgotten

    def mark(self: Books, news: News, out: Outcome, *, starts_here: bool = False) -> None:
        if not starts_here:
            real(self, news, out)

    return patch.object(Books, "_mark_what_is_forgotten", mark)


def _the_clock_was_right_when_it_started() -> Any:
    """Never doubt how long this Mac was off."""

    real = Node._look_at_the_wall

    def look(self: Node, now: Instant, out: Outcome, ahead: bool = False) -> None:
        self._by_the_wall = False
        real(self, now, out)

    return patch.object(Node, "_look_at_the_wall", look)


def _the_clock_counts_from_the_first_note() -> Any:
    """Compare with what the wall said when something was written, not when it was read."""

    real = Node._look_at_the_wall

    def look(self: Node, now: Instant, out: Outcome, ahead: bool = False) -> None:
        if not self._kept_since_the_start:
            self._clocks_were = now
        real(self, now, out, ahead)

    return patch.object(Node, "_look_at_the_wall", look)


def _only_the_first_in_line_sums_up() -> Any:
    """Rely on whoever has the turn, although it may not be able to."""

    real = Books.look_after

    def look_after(self: Books, *, turn: int | None, now: Instant, out: Outcome) -> None:
        real(self, turn=turn if turn == 0 else None, now=now, out=out)

    return patch.object(Books, "look_after", look_after)


def _all_that_is_to_go_or_nothing() -> Any:
    """Keep what a summary covers for as long as something else is still to go."""

    real = Books._drop_what_is_forgotten

    def drop(self: Books, now: Instant, out: Outcome) -> None:
        covers = (self._summary.covers if self._summary else None) or {}
        if all(covers.get(mac, 0) >= seq for mac, seq in self._to_forget.items()):
            real(self, now, out)

    return patch.object(Books, "_drop_what_is_forgotten", drop)


def _a_goal_may_bear_any_later_number() -> Any:
    """Turn the clock back to what the relay has confirmed, whatever was written since."""

    real = Books._put_dates_right

    def put_right(self: Books, now: Instant, out: Outcome) -> None:
        written, self._log = self._log, {}
        try:
            real(self, now, out)
        finally:
            self._log = written

    return patch.object(Books, "_put_dates_right", put_right)


def _hours_by_the_wall() -> Any:
    """Tell from the clock on the wall how long ago something was used."""

    def elapsed(purses: Any, now: Instant, boot: str) -> int:
        return max(0, now.wall_ms - int(purses["wall"]))

    return patch.object(node_module, "elapsed", elapsed)


def _an_hour_to_the_second() -> Any:
    """Let what was used go as soon as this Mac's own clock says that the hour is over."""

    real = node_module.two_purses

    def two_purses(*, request_ceiling: int) -> Any:
        purses = real(request_ceiling=request_ceiling)
        for purse, window in zip(purses.values(), (HOUR_MS, DAY_MS), strict=True):
            purse.window_ms = window
        return purses

    return patch.object(node_module, "two_purses", two_purses)


def _the_clock_goes_unwatched() -> Any:
    """Write down what the wall says only when something is used."""

    return patch.object(node_module, "_set_by", lambda then, now: 0)


def _keeping_all_it_used() -> Any:
    """Hold on to a share after the person has gone to another Mac."""

    def wanted(self: Node, name: str, whole: int, now: Instant) -> int:
        return self.purses[name].wanted(whole, now.steady_ms)

    return patch.object(Node, "_wanted", wanted)


def _everybody_lays_something_by() -> Any:
    """Keep one step on every Mac for the time out of touch, whoever is where."""

    return patch.object(Node, "_lays_by", lambda self, now: self.alone == "share")


def _nobody_asks_what_is_missing() -> Any:
    """Take the relay's word for it that there is nothing more."""

    return patch.object(Replica, "lacks", lambda self: {})


ONE_VOICE = {"one voice at a time"}
LIMIT = {"the limit holds"}

FOUND_BY_LUCK: dict[str, tuple[Mistake, set[str]]] = {
    "a grant counts from when it arrives, not from when it was asked for": (_grant_counted_from_arrival, ONE_VOICE),
    "the relay says yes to two at once": (_two_answers_at_once, ONE_VOICE),
    "a new process ignores what the last one was given": (
        _deaf_after_a_restart, {"the floor follows the person"},
    ),
    "whoever wants to hear nothing is taken to be nowhere": (
        _not_now_means_not_here, {"the floor follows the person"},
    ),
    "a Mac uses a larger share while it is still asking for it": (_share_raised_before_the_answer, LIMIT),
    "it speaks first and writes it down afterwards": (_speaking_before_writing_it_down, LIMIT),
    "a restored Mac writes before it has read its own log": (
        _writing_before_reading, {"every entry fits", "everything arrives"},
    ),
    "what is forgotten stays in the sealed entries": (
        _forgotten_only_in_the_state, {"forgotten is forgotten"},
    ),
    "a forgotten day comes back with a Mac that was away": (
        _a_note_counts_for_what_is_there, {"forgotten is forgotten", "everyone agrees"},
    ),
    "a resume lifts every pause, seen or not": (
        _resume_lifts_everything, {"a pause nobody lifted stands", "everyone agrees"},
    ),
}
"""With the promises that random stories see broken, usually within seconds."""

FOUND_BY_A_SCENE: dict[str, tuple[Mistake, Callable[[], None]]] = {
    "time asleep is not counted": (
        _asleep_time_not_counted, scenes.test_a_mac_that_wakes_up_does_not_go_on_where_it_stopped,
    ),
    "a grant nobody asked for is believed": (
        _grant_nobody_asked_for,
        scenes.test_a_new_process_does_not_go_by_what_the_greeting_says_about_the_floor,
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
    "a pause waits until the clocks agree": (
        _a_pause_waits_for_the_clocks,
        partial(
            scenes.test_while_the_clocks_disagree_requests_go_out_and_the_rest_waits, DAY_MS, "mac2"
        ),
    ),
    "what was written under next year's date is passed on": (
        _next_year_is_passed_on, scenes.test_a_minute_with_a_wrong_clock_costs_nothing,
    ),
    "a change that still waits is kept together with the logs": (
        _what_waits_is_summed_up, scenes.test_a_wrong_date_does_not_come_back_from_the_disk,
    ),
    "one wrong clock is enough to throw things away": (
        _one_clock_throws_things_away, scenes.test_a_wrong_clock_throws_nothing_away,
    ),
    "a summary counts for those who have read all of it": (
        _summaries_count_for_everybody, scenes.test_a_pause_lifted_long_ago_does_not_come_back,
    ),
    "an older Cortex sums up what it cannot read": (
        _summing_up_what_it_cannot_read,
        scenes.test_what_an_older_cortex_cannot_read_is_there_after_its_update,
    ),
    "what is forgotten is hidden, not erased": (
        _hidden_not_erased, scenes.test_what_is_forgotten_on_one_mac_is_gone_from_all_and_stays_away,
    ),
    "that a day is to be forgotten is itself forgotten after a month": (
        _a_note_goes_after_a_month,
        partial(scenes.test_a_mac_that_comes_back_after_months_brings_nothing_of_a_forgotten_day, 5),
    ),
    "a Mac that starts over keeps its own letters about a forgotten day": (
        _what_it_told_since_is_not_looked_at,
        partial(scenes.test_a_mac_that_comes_back_after_months_brings_nothing_of_a_forgotten_day, 1),
    ),
    "how long ago something was used is read off the wall": (
        _hours_by_the_wall,
        partial(scenes.test_setting_the_clock_does_not_refill_the_purse, "the process"),
    ),
    "an hour is over when a fast clock says so": (
        _an_hour_to_the_second, scenes.test_a_fast_clock_frees_nothing_before_the_hour_is_over,
    ),
    "nobody notices that the clock was set": (
        _the_clock_goes_unwatched,
        scenes.test_setting_the_clock_does_not_refill_the_purse_of_a_mac_out_of_touch,
    ),
    "a Mac nobody is at keeps all that it used": (
        _keeping_all_it_used, scenes.test_a_mac_nobody_is_at_keeps_one_step_and_not_all_it_used,
    ),
    "every Mac keeps something for the time out of touch": (
        _everybody_lays_something_by,
        scenes.test_what_there_is_for_one_lies_with_the_mac_the_person_was_at_last,
    ),
    "a Mac that starts over goes by its own summary": (
        _its_own_summary_is_as_good,
        scenes.test_starting_over_takes_nothing_from_a_mac_that_it_had_summed_up_itself,
    ),
    "what was read back is handed in once more": (
        _handing_in_whatever_was_read_back,
        scenes.test_what_was_handed_in_is_not_handed_in_again_on_the_same_line,
    ),
    "a page on which nothing is new ends the reading": (
        _a_page_with_nothing_new_is_the_last,
        scenes.test_what_was_handed_in_is_not_handed_in_again_on_the_same_line,
    ),
    "the greeting does not count as an answer about the summary": (
        _the_greeting_says_nothing_new,
        scenes.test_a_summary_that_only_the_next_greeting_confirms_lets_the_old_entries_go,
    ),
    "everything is forgotten up to a moment that is put right later": (
        _forgetting_up_to_some_wrong_moment,
        scenes.test_forgetting_everything_by_a_wrong_clock_means_the_same_on_every_mac,
    ),
    "a backup keeps what was forgotten since": (
        _a_backup_is_trusted,
        scenes.test_a_backup_does_not_bring_back_what_was_forgotten_since,
    ),
    "a clock that was ahead at the start is never doubted": (
        _the_clock_was_right_when_it_started,
        partial(
            scenes.test_a_mac_whose_clock_was_ahead_when_it_started_still_counts_what_it_used,
            "by the relay",
        ),
    ),
    "a clock that is set right before anything was written goes unseen": (
        _the_clock_counts_from_the_first_note,
        partial(
            scenes.test_a_mac_whose_clock_was_ahead_when_it_started_still_counts_what_it_used,
            "set right at once",
        ),
    ),
    "nobody steps in for a Mac that cannot sum up": (
        _only_the_first_in_line_sums_up,
        scenes.test_whoever_finds_that_a_summary_is_needed_writes_it_if_nobody_else_does,
    ),
    "nothing goes before everything can go": (
        _all_that_is_to_go_or_nothing,
        scenes.test_what_a_summary_covers_goes_although_something_newer_is_to_go_as_well,
    ),
    "the clock is turned back behind what is already written": (
        _a_goal_may_bear_any_later_number,
        scenes.test_a_later_goal_wins_although_the_clock_was_set_back_in_between,
    ),
    "nobody asks for what is missing": (
        _nobody_asks_what_is_missing,
        hostile.test_what_a_relay_keeps_back_is_missed_as_soon_as_another_mac_mentions_it,
    ),
}
"""These need several rare things in a row, so a scene in ``tests/link`` sets them up."""

__all__ = ["FOUND_BY_A_SCENE", "FOUND_BY_LUCK", "Refused"]
