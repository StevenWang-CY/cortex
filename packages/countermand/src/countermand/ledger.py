"""A front door for a program that wants to take back what it did.

::

    with Ledger("effects.db") as ledger:

        @ledger.effect("open-ticket")
        class OpenTicket: ...

        done = ledger.do("open-ticket", {"title": "Disk is full"}, key="run-42/step-3")
        ledger.undo("run-42")

A script or an agent calls and waits for the answer. Its ledger is one SQLite file,
kept by these rules:

*   A step is written down before it is made, together with what it takes to
    undo it, and what came of it afterwards.
*   What a key has made is not made again, however often it is asked for.
*   That something is wanted back is written down before anything else, also in
    the middle of a step, and also if there is nothing yet. It is not done again.
*   A step that somebody else has changed since is left alone.

The process may be killed at any line, and a call may end without an answer. The
step then stays open. Whoever asks for it next, to do or to undo it, looks what
is there, so an effect has to be able to find what it made.
"""

from __future__ import annotations

import inspect
import json
import os
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from threading import RLock
from typing import Any, Literal, Protocol, TypeVar

from countermand._file import File
from countermand._file import LedgerError as LedgerError


class TakenBack(LedgerError):
    """The step, or the run it belongs to, was taken back. It is not done again."""


class KeyReused(LedgerError):
    """The key stands for another change already."""


class Effect(Protocol):
    """One kind of change: how to make it, find it again and take it back.

    Arguments and receipts are JSON values. Every call has to come to an end: what
    could hang needs a time limit of its own, and raises when that has passed.

    An effect that replaces something has one more method. ``prepare(args, key)`` is
    called right before ``do``. It looks, touches nothing, and returns the arguments
    that ``do`` and ``find`` get instead. What it adds, for example the old text, is
    written down before the new one takes its place.
    """

    def do(self, args: Any, key: str) -> Any:
        """Make the change, and return a receipt: whatever ``undo`` will need.

        Leave the key where ``find`` can see it, in the very same act: as a
        label, as part of a name, as an idempotency key.
        """

    def find(self, args: Any, key: str) -> Any:
        """Return the receipt of what this key made, or ``None`` if nothing is there.

        After a crash there is no other receipt. So it holds what ``undo`` needs, and
        says how the thing was made, not how it looks by now.
        """

    def still_mine(self, receipt: Any) -> bool:
        """Say whether it is still as it was made. If not, it is somebody else's now.

        This is asked about something that is there. What rests on it counts as well:
        a folder in which somebody has put a file is not yours any more.
        """

    def undo(self, receipt: Any) -> None:
        """Take it back, so that ``find`` finds nothing.

        If the other side can do that on condition that nothing has changed, use it.
        Otherwise a change between ``still_mine`` and this is lost.
        """


E = TypeVar("E", bound="Effect | Callable[[], Effect]")


@dataclass(frozen=True, slots=True)
class Record:
    """What the ledger knows about one step."""

    key: str
    effect: str
    args: Any
    """What ``do`` and ``find`` were given."""
    phase: Literal["open", "made", "undone", "left"]
    """``open``: begun, and nobody knows what came of it. ``made``: it was there at
    the last look. ``undone``: nothing of it was. ``left``: it is somebody else's now."""
    receipt: Any = None
    trouble: str = ""
    """Why it has not been undone, although somebody has asked for that."""
    wanted_back: bool = False
    """Somebody has asked for it back, and that has yet to be done."""


_STANDING = ("open", "made")
"""Phases in which something is there, or may be."""

_TABLES = (
    """
    CREATE TABLE steps (
        number INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT NOT NULL UNIQUE,
        asked TEXT NOT NULL,
        effect TEXT NOT NULL,
        args TEXT NOT NULL,
        phase TEXT NOT NULL,
        receipt TEXT NOT NULL
    )
    """,
    "CREATE TABLE taken_back (name TEXT PRIMARY KEY)",
)


class Ledger:
    """Everything one program did, and how to take it back.

    Keys are paths, like those of files. ``run-42/step-3`` lies in ``run-42``, and
    whoever takes back ``run-42`` takes back all that lies in it.

    Threads may share a ledger. They take turns, one whole step at a time.
    """

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self._file = File(os.fsdecode(path), _TABLES)
        self._effects: dict[str, Any] = {}
        self._proven: set[str] = set()
        """Effects that have found what they had made."""
        self._turn = RLock()
        self._at_hand: list[str | None] = []
        """The key of what is being made, or ``None`` while something is taken back. It
        is more than one if an effect asks for more."""
        self._later: list[str] = []
        """What was asked back in the middle of that."""

    def __enter__(self) -> Ledger:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Let go of the file, once the step at hand is through."""

        if self._file.is_ours():
            with self._turn:
                self._file.close()

    def effect(self, name: str) -> Callable[[E], E]:
        """Teach the ledger one kind of change. A class is used through one instance."""

        def learn(effect: E) -> E:
            if name in self._effects:
                raise ValueError(f"there is already an effect called {name!r}")
            ready: Any = effect
            if isinstance(effect, type) or not hasattr(effect, "do"):
                ready = ready()
            for method in ("do", "find", "still_mine", "undo", "prepare"):
                call = getattr(ready, method, None)
                if call is None and method != "prepare":
                    raise TypeError(f"the effect {name!r} has no {method}()")
                if inspect.iscoroutinefunction(call):
                    raise TypeError(
                        f"{method}() of {name!r} is asynchronous, and nobody here awaits it. "
                        "Make it a plain function, and call the ledger with asyncio.to_thread()"
                    )
            self._effects[name] = ready
            return effect

        return learn

    # -- doing and undoing -------------------------------------------------

    def do(self, effect: str, args: Any, *, key: str) -> Record:
        """Make this change, unless this key has made it before.

        If this returns, the change stands. If it raises, there was no good answer,
        and the step stays open, because what was asked for may still arrive. The same
        call again looks what is there, and makes the change if nothing is.

        It raises :class:`TakenBack` if the key was taken back. If that happens while
        the change is being made, it is undone at once.
        """

        args = _plain(args)
        asked = _canonical([effect, args])
        with self._at_work(_checked(key)):
            maker, step = self._called(effect), self._get(key)
            if name := self._taken_back(key):
                raise _refusal(name, step)
            if step is not None:
                if self._file.run("SELECT asked FROM steps WHERE key = :key", key=key) != [(asked,)]:
                    raise KeyReused(f"{key} already stands for another change, by {step.effect!r}")
                step = self._look(step)
                if step.phase == "made":
                    return step
            ready = _plain(maker.prepare(args, key)) if hasattr(maker, "prepare") else args
            step = self._begin(Record(key, effect, ready, "open"), asked)
            step, error = self._make(maker, step)
            if name := self._taken_back(key):
                raise _refusal(name, self._take_back(step)) from error
            if error is not None and step.phase == "open":
                raise error
            self._prove(step)
            return step

    def undo(self, name: str) -> tuple[Record, ...]:
        """Take back a step, or a run with all that lies in it, the newest step first.

        Nothing can be done under that name any more, even if nothing was done yet.
        The answer holds every step that was there, or may have been, with what became
        of it: ``undone``, or ``left`` because somebody has changed it since. A step
        with ``trouble`` still stands. Ask again then, and also if the process died
        before it could answer.

        That it is wanted back is written down at once. Then this waits for the step
        at hand. If it is called by that very step, from its effect or from a signal
        handler, it cannot wait, and the answer says how things stand. They are taken
        back as soon as the step is through.
        """

        self._file.run("INSERT OR IGNORE INTO taken_back VALUES (:name)", name=_checked(name))
        before = {step.key for step in self._under(name) if step.phase in _STANDING}
        with self._turn:
            if self._at_hand:
                if name not in self._later:
                    self._later.append(name)
                why = "it is taken back as soon as the step at hand is through"
                return tuple(
                    replace(step, trouble=why, wanted_back=True)
                    for step in reversed(self._under(name))
                    if step.phase in _STANDING
                )
            with self._at_work():
                return self._take_back_all(name, before)

    def records(self, name: str | None = None) -> tuple[Record, ...]:
        """Every step, or every step under a name, in the order they were begun.

        This waits for nobody, not even for the step at hand.
        """

        steps = self._select("1") if name is None else self._under(_checked(name))
        names = {taken for (taken,) in self._file.run("SELECT name FROM taken_back")}
        return tuple(
            replace(step, wanted_back=True)
            if step.phase in _STANDING and not names.isdisjoint(_names_of(step.key))
            else step
            for step in steps
        )

    # -- one step ------------------------------------------------------------

    @contextmanager
    def _at_work(self, key: str | None = None) -> Iterator[None]:
        """One at a time, and afterwards what was asked back in the middle of it."""

        self._file.check()
        with self._turn:
            if key in self._at_hand:
                raise LedgerError(f"{key} is being made right now, and its own effect asks for it")
            before = len(self._at_hand)
            try:
                # Ctrl-C can come at any call, also at this one.
                self._at_hand.append(key)
                yield
            finally:
                del self._at_hand[before:]
                if not self._at_hand:
                    self._catch_up()

    def _catch_up(self) -> None:
        """Take back what somebody has asked for in the middle of a step."""

        try:
            self._at_hand.append(None)
            for name in self._later:  # An undo may ask for more. Each name gets one turn.
                self._take_back_all(name)
        finally:
            self._at_hand.clear()
            self._later.clear()

    def _make(self, maker: Effect, step: Record) -> tuple[Record, Exception | None]:
        """Make it. What counts afterwards is what is there, not how the call ended."""

        try:
            receipt = _plain(maker.do(step.args, step.key))
            if receipt is None:
                raise TypeError(f"do() of {step.effect!r} returned no receipt")
        except Exception as error:
            return self._look(step), error
        return self._write(replace(step, phase="made", receipt=receipt)), None

    def _look(self, step: Record) -> Record:
        """Settle an open step if something is there. If not, it may still arrive."""

        if step.phase == "open" and (receipt := self._found(step)) is not None:
            return self._write(replace(step, phase="made", receipt=receipt))
        return step

    def _found(self, step: Record) -> Any:
        receipt = _plain(self._called(step.effect).find(step.args, step.key))
        if receipt is not None:
            self._proven.add(step.effect)
        return receipt

    def _prove(self, made: Record) -> None:
        """Let each kind of effect find something once, on its first day.

        What does not find it now will not find it after a crash, and then nobody
        knows that something is there. An undo that failed would pass for a good one.
        """

        if made.effect in self._proven:
            return
        try:
            receipt = self._found(made)
        except Exception:
            return
        if receipt is None:
            raise LedgerError(
                f"{made.key} was made, but find() of {made.effect!r} does not see it. "
                "After a crash nobody could take it back"
            )

    def _take_back_all(self, name: str, others: Collection[str] = ()) -> tuple[Record, ...]:
        """Take back what stands under this name. ``others`` have stood a moment ago."""

        return tuple(
            self._take_back(step) if step.phase in _STANDING else step
            for step in reversed(self._under(name))
            if step.phase in _STANDING or step.key in others
        )

    def _take_back(self, step: Record) -> Record:
        """Undo one step unless it is somebody else's now, and look what is there."""

        trouble = "it is still there"
        try:
            effect, receipt = self._called(step.effect), self._found(step)
            if receipt is None:
                return self._write(replace(step, phase="undone"))
            if step.phase == "open":
                step = self._write(replace(step, phase="made", receipt=receipt))
            try:
                if not effect.still_mine(step.receipt):
                    return self._write(replace(step, phase="left"))
                effect.undo(step.receipt)
            except Exception as error:
                trouble = _text(error)
            receipt = self._found(step)
            if receipt is None:
                return self._write(replace(step, phase="undone"))
            # A call without an answer can have got through after all, and then there
            # were two. What is there now is what the next attempt is about.
            step = self._write(replace(step, receipt=receipt))
        except Exception as error:
            trouble = _text(error)
        return replace(step, trouble=trouble, wanted_back=True)

    def _called(self, name: str) -> Any:
        effect = self._effects.get(name)
        if effect is None:
            raise LedgerError(f"no effect is called {name!r} here")
        return effect

    # -- the file --------------------------------------------------------------

    def _get(self, key: str) -> Record | None:
        return next(iter(self._select("key = :key", key=key)), None)

    def _under(self, name: str) -> tuple[Record, ...]:
        """The step of this name, and every step that lies in it."""

        inside = "substr(key, 1, length(:name) + 1) = :name || '/'"
        return self._select(f"key = :name OR {inside}", name=name)

    def _select(self, where: str, **values: str) -> tuple[Record, ...]:
        """Steps, the oldest first."""

        columns = "key, effect, args, phase, receipt"
        rows = self._file.run(f"SELECT {columns} FROM steps WHERE {where} ORDER BY number", **values)
        return tuple(
            Record(key, effect, json.loads(args), phase, json.loads(receipt))
            for key, effect, args, phase, receipt in rows
        )

    def _begin(self, step: Record, asked: str) -> Record:
        """Write it down before it is made. If it was tried before, it is now the newest."""

        self._file.run(
            "INSERT OR REPLACE INTO steps (key, asked, effect, args, phase, receipt)"
            " VALUES (:key, :asked, :effect, :args, 'open', 'null')",
            key=step.key, asked=asked, effect=step.effect, args=json.dumps(step.args),
        )
        return step

    def _write(self, step: Record) -> Record:
        """Write down what came of it."""

        self._file.run(
            "UPDATE steps SET phase = :phase, receipt = :receipt WHERE key = :key",
            key=step.key, phase=step.phase, receipt=json.dumps(step.receipt),
        )
        return step

    def _taken_back(self, key: str) -> str | None:
        """The name under which somebody has asked for it back."""

        for name in _names_of(key):
            if self._file.run("SELECT 1 FROM taken_back WHERE name = :name", name=name):
                return name
        return None


# -- names and values --------------------------------------------------------------


def _checked(name: str) -> str:
    if not isinstance(name, str):
        raise TypeError(f"a name is text, and not {name!r}")
    if not all(name.split("/")):
        raise ValueError(f"{name!r} is not a name. No part between slashes may be empty")
    return name


def _names_of(key: str) -> list[str]:
    """The key, and before it everything it lies in: ``a``, ``a/b``, ``a/b/c``."""

    parts = key.split("/")
    return ["/".join(parts[:depth]) for depth in range(1, len(parts) + 1)]


def _refusal(name: str, step: Record | None) -> TakenBack:
    """Why a step is not done, and what is still there of it."""

    if step is None or step.phase == "undone":
        return TakenBack(f"{name} was taken back")
    if step.phase == "left":
        return TakenBack(f"{step.key} was left to whoever has changed it since")
    stands = "still stands" if step.phase == "made" else "may still be there"
    why = f": {step.trouble}" if step.trouble else ""
    return TakenBack(f"{name} was taken back, but {step.key} {stands}{why}")


def _plain(value: Any) -> Any:
    """The value as it will be read back. It raises if JSON cannot write it as it is."""

    return json.loads(json.dumps(value, allow_nan=False), object_pairs_hook=_once)


def _once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """JSON has names of text only, so 1 and "1" become one."""

    names = dict(pairs)
    if len(names) < len(pairs):
        raise ValueError(f"two names are the same in JSON, in {list(names)}")
    return names


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True)


def _text(error: Exception) -> str:
    """Some errors have no text, but all have a name."""

    return str(error) or type(error).__name__
