"""Which Macs belong, as far as this one knows, and what it would like changed.

The chain of statements itself is :mod:`~cortex.link.roster`. This is one Mac's
place in it: it follows the chain, takes the new keys it is handed, and makes
statements of its own. The relay puts everybody's statements into one order. If
two Macs speak at once, the second is refused, reads what the first one said,
and says its own again if it still means something.

Three wishes end in a statement:

*   **Let this Mac in.** Somebody waits at the meeting place, so the wish ends
    with the connection.
*   **Shut that Mac out.** The person said so. It is kept until it is done.
*   **Goodbye.** A Mac that wants to leave says so in its log, for everybody to
    read. It cannot shut itself out: it would know the key it leaves behind.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from cortex.link.chain import Replica, Tip
from cortex.link.envelope import Card, new_key
from cortex.link.outcome import Belonging, Outcome, Trouble
from cortex.link.roster import Roster, Statement
from cortex.link.wire import Refused


class Membership:
    """One Mac's view of the roster."""

    def __init__(self, roster: Roster, replica: Replica, kept: Mapping[str, Any]) -> None:
        self.roster = roster
        self.online = False
        self.unlinking: list[str] = list(kept.get("unlinking") or [])
        """Macs the person shut out here, but not yet for the others."""
        self._replica = replica
        self._arriving: Card | None = None
        self._said: Statement | None = None
        """The statement that is under way to the relay."""
        self._ends: dict[str, Tip] = {}
        """Where logs that are to end do end, according to the relay."""

    # -- following the chain -----------------------------------------------

    def follow(self, statements: Sequence[Statement], out: Outcome) -> bool:
        """Adopt a longer chain if it continues the one already trusted.

        False if it does not, or if this Mac no longer belongs.
        """

        roster, keyring = self.roster, self._replica.keyring
        me, known = self._replica.identity, len(roster.statements)
        if tuple(statements[:known]) != roster.statements:
            out.news.append(Trouble("relay differs", me.mac, "roster"))
            return False
        try:
            for statement in statements[known:]:
                roster = roster.after(statement)
                key = roster.new_key(me)
                if key is not None:
                    keyring = keyring.with_epoch(roster.epoch, key)
        except (Refused, ValueError) as error:
            out.news.append(Trouble("relay differs", me.mac, str(error)[:200]))
            return False
        if me.mac not in roster.cards:
            out.news.append(Trouble("unlinked", me.mac))
            return False
        if roster is not self.roster:
            if keyring is not self._replica.keyring:
                self._replica.keyring = out.keys = keyring
            self._adopt(roster, out)
        return True

    def hear(self, statement: Statement, out: Outcome) -> bool:
        """One more statement was made, perhaps by this Mac."""

        if statement == self._said:
            self._said = None
        return self.follow([*self.roster.statements, statement], out)

    def _adopt(self, roster: Roster, out: Outcome) -> None:
        self.roster = roster
        self._replica.cards, self._replica.ended = roster.known, roster.ended
        out.keep["roster"] = list(roster.statements)
        out.news.append(Belonging(frozenset(roster.cards)))
        if self._arriving is not None and self._arriving.mac in roster.known:
            self._arriving = None
        if any(mac not in roster.cards for mac in self.unlinking):
            self.unlinking = [mac for mac in self.unlinking if mac in roster.cards]
            out.keep["unlinking"] = list(self.unlinking) or None

    # -- making statements -------------------------------------------------

    def let_in(self, card: Card, out: Outcome) -> None:
        self._arriving = card
        self.speak_up(out)

    def shut_out(self, mac: str, out: Outcome) -> None:
        if mac in self.roster.cards and mac != self._replica.mac and mac not in self.unlinking:
            self.unlinking.append(mac)
            out.keep["unlinking"] = list(self.unlinking)
        self.speak_up(out)

    def speak_up(self, out: Outcome) -> None:
        """Send the relay the next statement this Mac wants made, if there is one.

        One at a time: each names the one before it, and each is either passed
        on to everybody or refused.
        """

        if not self.online or self._said is not None:
            return
        self._said = self._next()
        if self._said is not None:
            out.send.append({"op": "roster", "statement": self._said})

    def _next(self) -> Statement | None:
        me = self._replica.identity
        if self._arriving is not None:
            return self.roster.letting_in(self._arriving, me)
        said_goodbye = [mac for mac, info in self._replica.state.macs.items() if info.value.left]
        for gone in [*self.unlinking, *said_goodbye]:
            if gone in self.roster.cards and gone != me.mac:
                last = self._ends.get(gone, self._replica.tip(gone))
                return self.roster.shutting_out(gone, last, new_key(), me)
        return None

    def refused(self, message: Mapping[str, Any], out: Outcome) -> None:
        """Say it again if there is a reason to expect another answer.

        Somebody else's statement may have taken the place, or the log that is
        to end is longer than this Mac knew.
        """

        said, self._said = self._said, None
        if said is None:
            return
        wiser = len(self.roster.statements) >= said["n"]
        if message["why"] != "out of turn":
            if self._arriving is not None:
                out.news.append(Trouble("not let in", self._arriving.mac, str(message["why"])))
                self._arriving, wiser = None, True
        elif "tip" in message and message["tip"] != said.get("last"):
            self._ends[said["removes"]] = Tip(*message["tip"])
            wiser = True
        if wiser:
            self.speak_up(out)

    def went_down(self) -> None:
        self.online = False
        self._arriving = self._said = None
        self._ends.clear()


__all__ = ["Membership"]
