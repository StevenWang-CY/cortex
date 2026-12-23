"""What the ledger promises to a script or an agent, one promise at a time."""

from __future__ import annotations

import asyncio
import errno
import fcntl
import os
import signal
import sqlite3
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from countermand import KeyReused, Ledger, LedgerError, Record, TakenBack

BOLT = {"size": 8}


class Shelf:
    """A place where things can be put, found and taken away. And it can fail."""

    def __init__(self) -> None:
        self.things: dict[str, Any] = {}
        self.calls: list[str] = []
        self.fails: dict[str, Exception] = {}
        self.during: dict[str, Callable[[], object]] = {}
        """What happens in the middle of a call, once."""

    def _call(self, what: str) -> None:
        self.calls.append(what)
        self.during.pop(what, lambda: None)()
        if what in self.fails:
            raise self.fails[what]

    def do(self, args: Any, key: str) -> Any:
        self._call("do")
        self.things[key] = args
        self._call("answer")
        return {"label": key, "was": args}

    def find(self, args: Any, key: str) -> Any:
        self._call("find")
        return {"label": key, "was": args} if key in self.things else None

    def still_mine(self, receipt: Any) -> bool:
        self._call("look")
        return bool(self.things[receipt["label"]] == receipt["was"])

    def undo(self, receipt: Any) -> None:
        self._call("undo")
        del self.things[receipt["label"]]


@pytest.fixture
def shelf() -> Shelf:
    return Shelf()


@pytest.fixture
def ledger(tmp_path: Path, shelf: Shelf) -> Iterator[Ledger]:
    with Ledger(tmp_path / "effects.db") as ledger:
        ledger.effect("put")(shelf)
        yield ledger


def phases(records: tuple[Record, ...]) -> dict[str, str]:
    return {record.key: record.phase for record in records}


# -- doing ----------------------------------------------------------------------


def test_a_key_is_done_once_however_often_it_is_asked_for(ledger: Ledger, shelf: Shelf) -> None:
    first = ledger.do("put", BOLT, key="run/1")
    # The answer is known, so nobody has to be reached for it.
    shelf.fails["find"] = ConnectionError("no line")
    assert first == ledger.do("put", BOLT, key="run/1") == ledger.records()[0]
    assert (first.phase, first.receipt) == ("made", {"label": "run/1", "was": BOLT})
    assert shelf.calls.count("do") == 1


@pytest.mark.parametrize("other", [{"size": 10}, {"size": 8.0}, {"size": 8, "long": True}, None])
def test_a_key_stands_for_one_change(ledger: Ledger, shelf: Shelf, other: Any) -> None:
    ledger.effect("push")(Shelf())
    ledger.do("put", BOLT, key="run/1")
    for effect, args in (("put", other), ("push", BOLT)):
        with pytest.raises(KeyReused, match="run/1 already stands for another change, by 'put'"):
            ledger.do(effect, args, key="run/1")
    assert shelf.things == {"run/1": BOLT}


def test_arguments_are_the_same_in_any_order(ledger: Ledger) -> None:
    first = ledger.do("put", {"sizes": (8, 10), "of": "steel"}, key="run/1")
    assert first == ledger.do("put", {"of": "steel", "sizes": [8, 10]}, key="run/1")


def test_what_was_refused_may_be_tried_again(ledger: Ledger, shelf: Shelf) -> None:
    shelf.fails["do"] = OSError("the shelf is out of reach")
    for _ in range(2):
        with pytest.raises(OSError, match="out of reach"):
            ledger.do("put", BOLT, key="run/1")
    # Nothing is there. But a request that was refused and one that is late look alike.
    assert phases(ledger.records()) == {"run/1": "open"}
    shelf.fails.clear()
    assert ledger.do("put", BOLT, key="run/1").phase == "made"


def test_a_change_without_an_answer_is_found(ledger: Ledger, shelf: Shelf) -> None:
    shelf.fails["answer"] = TimeoutError("no answer")
    done = ledger.do("put", BOLT, key="run/1")
    assert done.receipt == {"label": "run/1", "was": BOLT}
    assert shelf.calls.count("do") == 1


def test_a_step_that_was_left_open_is_looked_for_before_it_is_made(
    ledger: Ledger, shelf: Shelf
) -> None:
    shelf.fails.update(answer=TimeoutError("no answer"), find=ConnectionError("no line"))
    with pytest.raises(ConnectionError):
        ledger.do("put", BOLT, key="run/1")
    shelf.fails.clear()
    assert ledger.do("put", BOLT, key="run/1").phase == "made"
    assert shelf.calls.count("do") == 1


def test_an_effect_that_returns_nothing_is_not_believed(ledger: Ledger, shelf: Shelf) -> None:
    make = shelf.do
    shelf.do = lambda args, key: None if make(args, key) else None  # type: ignore[method-assign]
    assert ledger.do("put", BOLT, key="run/1").receipt == {"label": "run/1", "was": BOLT}
    shelf.do = lambda args, key: None  # type: ignore[method-assign]
    with pytest.raises(TypeError, match="no receipt"):
        ledger.do("put", BOLT, key="run/2")
    assert phases(ledger.records()) == {"run/1": "made", "run/2": "open"}


def test_nothing_is_made_that_cannot_be_written_down(ledger: Ledger, shelf: Shelf) -> None:
    for args in ({"when": object()}, {"score": float("nan")}, {1: "a", "1": "b"}):
        with pytest.raises((TypeError, ValueError)):
            ledger.do("put", args, key="run/1")
    with pytest.raises(LedgerError, match="'pull'"):
        ledger.do("pull", BOLT, key="run/1")
    for name in ("", "run/", "/1", "run//1"):
        with pytest.raises(ValueError, match="not a name"):
            ledger.do("put", BOLT, key=name)
    assert shelf.calls == [] and ledger.records() == ()


@pytest.mark.parametrize("name", [7, None, b"run", ("run", 1)])
def test_a_name_is_text(ledger: Ledger, name: Any) -> None:
    for ask in (ledger.undo, lambda name: ledger.do("put", BOLT, key=name)):
        with pytest.raises(TypeError, match="a name is text"):
            ask(name)
    # Nothing was closed under that name by mistake.
    assert ledger.do("put", BOLT, key="7/run").phase == "made"


# -- what replaces something ------------------------------------------------------


class Label:
    """There is one, and whoever writes on it wipes out what it said."""

    def __init__(self, text: str = "nails") -> None:
        self.text = text
        self.out_of_ink = False

    def prepare(self, args: Any, key: str) -> Any:
        return {**args, "old": self.text}

    def do(self, args: Any, key: str) -> Any:
        if self.out_of_ink:
            raise OSError("out of ink")
        self.text = args["text"]
        return args

    def find(self, args: Any, key: str) -> Any:
        return args if self.text == args["text"] else None

    def still_mine(self, receipt: Any) -> bool:
        return bool(self.text == receipt["text"])

    def undo(self, receipt: Any) -> None:
        self.text = receipt["old"]


def test_what_was_there_before_comes_back(ledger: Ledger) -> None:
    label = Label()
    ledger.effect("write")(label)
    done = ledger.do("write", {"text": "bolts"}, key="run/1")
    # The same call again is the same change, although the old text is another one now.
    assert done == ledger.do("write", {"text": "bolts"}, key="run/1")
    assert done.args == {"text": "bolts", "old": "nails"} and label.text == "bolts"
    assert phases(ledger.undo("run")) == {"run/1": "undone"} and label.text == "nails"


def test_what_is_there_before_is_read_again_for_every_try(ledger: Ledger) -> None:
    label = Label()
    ledger.effect("write")(label)
    label.out_of_ink = True
    with pytest.raises(OSError, match="ink"):
        ledger.do("write", {"text": "bolts"}, key="run/1")
    label.text, label.out_of_ink = "screws", False
    ledger.do("write", {"text": "bolts"}, key="run/1")
    ledger.undo("run")
    assert label.text == "screws"


# -- undoing --------------------------------------------------------------------


def test_a_run_is_taken_back_from_its_end(ledger: Ledger, shelf: Shelf) -> None:
    for key in ("run/1", "run", "run/2", "run/sub/1", "run-2/1", "ru", "run0"):
        ledger.do("put", BOLT, key=key)
    undone = ledger.undo("run")
    assert [record.key for record in undone] == ["run/sub/1", "run/2", "run", "run/1"]
    assert {record.phase for record in undone} == {"undone"}
    assert sorted(shelf.things) == ["ru", "run-2/1", "run0"]
    assert phases(ledger.records("run-2")) == {"run-2/1": "made"}


def test_the_newest_step_is_the_one_that_was_made_last(ledger: Ledger, shelf: Shelf) -> None:
    shelf.fails["do"] = OSError("out of reach")
    with pytest.raises(OSError, match="reach"):
        ledger.do("put", BOLT, key="run/1")
    shelf.fails.clear()
    for key in ("run/2", "run/1"):
        ledger.do("put", BOLT, key=key)
    assert [record.key for record in ledger.undo("run")] == ["run/1", "run/2"]


def test_one_step_can_be_taken_back_alone(ledger: Ledger, shelf: Shelf) -> None:
    ledger.do("put", BOLT, key="run/1")
    ledger.do("put", BOLT, key="run/2")
    assert phases(ledger.undo("run/1")) == {"run/1": "undone"}
    assert list(shelf.things) == ["run/2"]
    assert ledger.do("put", BOLT, key="run/3").phase == "made"


@pytest.mark.parametrize("name", ["run", "run/sub", "run/sub/1"])
def test_an_undo_that_comes_first_counts(ledger: Ledger, shelf: Shelf, name: str) -> None:
    assert ledger.undo(name) == ()
    with pytest.raises(TakenBack, match=f"^{name} was taken back$"):
        ledger.do("put", BOLT, key="run/sub/1")
    assert shelf.things == {} and ledger.records() == ()
    assert ledger.do("put", BOLT, key="running/1").phase == "made"


def test_what_was_taken_back_stays_gone(ledger: Ledger, shelf: Shelf) -> None:
    ledger.do("put", BOLT, key="run/1")
    ledger.undo("run/1")
    with pytest.raises(TakenBack):
        ledger.do("put", BOLT, key="run/1")
    assert ledger.undo("run/1") == () and shelf.things == {}


def test_what_somebody_else_changed_is_left_alone(ledger: Ledger, shelf: Shelf) -> None:
    for key in ("run/1", "run/2"):
        ledger.do("put", BOLT, key=key)
    shelf.things["run/2"] = "a bird has nested here"
    # The step before it goes all the same.
    assert phases(ledger.undo("run")) == {"run/2": "left", "run/1": "undone"}
    assert ledger.undo("run") == () and shelf.things == {"run/2": "a bird has nested here"}
    with pytest.raises(TakenBack, match="run/2 was left to whoever has changed it"):
        ledger.do("put", BOLT, key="run/2")


def test_what_somebody_has_put_into_it_makes_it_theirs(ledger: Ledger, tmp_path: Path) -> None:
    """Every step is taken back by itself. What rests on it, its own effect has to see."""

    class Folder:
        def do(self, args: Any, key: str) -> Any:
            (tmp_path / args["name"]).mkdir()
            return args

        def find(self, args: Any, key: str) -> Any:
            return args if (tmp_path / args["name"]).exists() else None

        def still_mine(self, receipt: Any) -> bool:
            return not any((tmp_path / receipt["name"]).iterdir())

        def undo(self, receipt: Any) -> None:
            (tmp_path / receipt["name"]).rmdir()

    class Draft(Shelf):
        def do(self, args: Any, key: str) -> Any:
            (tmp_path / args["name"]).write_text("a draft")
            return super().do(args, key)

        def undo(self, receipt: Any) -> None:
            super().undo(receipt)
            (tmp_path / receipt["was"]["name"]).unlink()

    draft = Draft()
    ledger.effect("folder")(Folder)
    ledger.effect("draft")(draft)
    for run in ("one", "two"):
        ledger.do("folder", {"name": run}, key=f"{run}/1")
        ledger.do("draft", {"name": f"{run}/draft.md"}, key=f"{run}/2")
    draft.things["one/2"] = "an hour of work"
    assert phases(ledger.undo("one")) == {"one/2": "left", "one/1": "left"}
    assert phases(ledger.undo("two")) == {"two/2": "undone", "two/1": "undone"}
    assert [(tmp_path / name).exists() for name in ("one/draft.md", "two")] == [True, False]


def test_nobody_is_asked_whose_it_is_if_it_is_gone(ledger: Ledger, shelf: Shelf) -> None:
    ledger.do("put", BOLT, key="run/1")
    shelf.things.clear()
    assert phases(ledger.undo("run")) == {"run/1": "undone"}
    assert "look" not in shelf.calls and "undo" not in shelf.calls


def test_what_cannot_be_undone_says_so_and_can_be_tried_again(ledger: Ledger, shelf: Shelf) -> None:
    ledger.do("put", BOLT, key="run/1")
    ledger.do("put", BOLT, key="run/2")
    shelf.fails["undo"] = PermissionError("the shelf is locked")
    stuck = ledger.undo("run")
    assert [(r.phase, r.trouble) for r in stuck] == [("made", "the shelf is locked")] * 2
    with pytest.raises(TakenBack, match="^run was taken back, but run/1 still stands$"):
        ledger.do("put", BOLT, key="run/1")
    shelf.fails.clear()
    assert phases(ledger.undo("run")) == {"run/2": "undone", "run/1": "undone"}


@pytest.mark.parametrize("where", ["look", "undo"])
def test_an_error_without_a_text_is_trouble_too(ledger: Ledger, shelf: Shelf, where: str) -> None:
    ledger.do("put", BOLT, key="run/1")
    shelf.fails[where] = PermissionError()
    (stuck,) = ledger.undo("run")
    assert (stuck.phase, stuck.trouble) == ("made", "PermissionError")


def test_an_undo_without_an_answer_has_still_worked(ledger: Ledger, shelf: Shelf) -> None:
    ledger.do("put", BOLT, key="run/1")
    take = shelf.undo

    def without_an_answer(receipt: Any) -> None:
        take(receipt)
        raise TimeoutError("no answer")

    shelf.undo = without_an_answer  # type: ignore[method-assign]
    assert phases(ledger.undo("run")) == {"run/1": "undone"}


def test_an_undo_is_believed_only_after_looking(ledger: Ledger, shelf: Shelf) -> None:
    ledger.do("put", BOLT, key="run/1")
    shelf.undo = lambda receipt: None  # type: ignore[method-assign]
    (stuck,) = ledger.undo("run")
    assert (stuck.phase, stuck.trouble) == ("made", "it is still there")


# -- calls that end without an answer, and arrive later ---------------------------------


class SlowDesk:
    """Takes orders under a label. Some get no answer, and arrive later."""

    def __init__(self) -> None:
        self.orders: list[tuple[int, str]] = []
        self.late: list[str] = []
        self.slow = False
        self.count = 0

    def arrive(self) -> None:
        for label in self.late:
            self.count += 1
            self.orders.append((self.count, label))
        self.late.clear()

    def do(self, args: Any, key: str) -> Any:
        self.late.append(key)
        if self.slow:
            raise TimeoutError("no answer")
        self.arrive()
        return self.count

    def find(self, args: Any, key: str) -> Any:
        return next((number for number, label in self.orders if label == key), None)

    def still_mine(self, receipt: Any) -> bool:
        return True

    def undo(self, receipt: Any) -> None:
        self.orders = [order for order in self.orders if order[0] != receipt]


@pytest.fixture
def desk(ledger: Ledger) -> SlowDesk:
    desk = SlowDesk()
    ledger.effect("order")(desk)
    return desk


def test_what_arrives_after_its_call_has_failed_is_known(ledger: Ledger, desk: SlowDesk) -> None:
    desk.slow = True
    with pytest.raises(TimeoutError):
        ledger.do("order", {}, key="run/1")
    desk.arrive()
    assert ledger.do("order", {}, key="run/1").receipt == 1 and len(desk.orders) == 1


def test_what_arrives_after_its_call_has_failed_can_be_undone(
    ledger: Ledger, desk: SlowDesk
) -> None:
    desk.slow = True
    with pytest.raises(TimeoutError):
        ledger.do("order", {}, key="run/1")
    desk.arrive()
    (undone,) = ledger.undo("run")
    assert (undone.phase, undone.receipt, desk.orders) == ("undone", 1, [])


def test_if_two_have_arrived_both_can_be_undone(ledger: Ledger, desk: SlowDesk) -> None:
    desk.slow = True
    with pytest.raises(TimeoutError):
        ledger.do("order", {}, key="run/1")
    late, desk.late, desk.slow = desk.late, [], False
    assert ledger.do("order", {}, key="run/1").receipt == 1
    desk.late = late
    desk.arrive()
    # Once more, as after every trouble.
    assert [r.trouble for r in ledger.undo("run")] == ["it is still there"] and len(desk.orders) == 1
    assert phases(ledger.undo("run")) == {"run/1": "undone"} and desk.orders == []


@pytest.mark.parametrize("asked", ["still_mine", "undo"])
def test_of_two_that_arrived_the_one_that_is_gone_holds_up_nobody(
    ledger: Ledger, desk: SlowDesk, asked: str
) -> None:
    """The undo of one worked, and nobody has written that down."""

    ledger.do("order", {}, key="run/1")
    desk.late = ["run/1"]
    desk.arrive()
    desk.undo(1)
    answer = getattr(desk, asked)

    def strictly(receipt: Any) -> Any:
        if receipt not in dict(desk.orders):
            raise LookupError(f"there is no order {receipt}")
        return answer(receipt)

    setattr(desk, asked, strictly)
    assert [r.trouble for r in ledger.undo("run")] == ["there is no order 1"]
    assert phases(ledger.undo("run")) == {"run/1": "undone"} and desk.orders == []


def test_what_nobody_can_look_at_stays_open_and_wanted_back(ledger: Ledger, shelf: Shelf) -> None:
    shelf.fails.update(do=TimeoutError("no answer"), find=ConnectionError("no line"))
    with pytest.raises(ConnectionError):
        ledger.do("put", BOLT, key="run/1")
    (stuck,) = ledger.undo("run/1")
    assert (stuck.phase, stuck.trouble, stuck.wanted_back) == ("open", "no line", True)
    assert [step.wanted_back for step in ledger.records()] == [True]
    # The line is back, and the program tries its step again.
    shelf.fails.clear()
    with pytest.raises(TakenBack, match="run/1 may still be there$"):
        ledger.do("put", BOLT, key="run/1")
    assert shelf.things == {}
    assert ledger.undo("run/1") == ledger.records()
    assert [(step.phase, step.wanted_back) for step in ledger.records()] == [("undone", False)]


def test_what_replaced_nothing_is_undone_without_being_touched(ledger: Ledger) -> None:
    label = Label()
    ledger.effect("write")(label)
    label.out_of_ink = True
    with pytest.raises(OSError, match="ink"):
        ledger.do("write", {"text": "bolts"}, key="run/1")
    label.text = "screws"
    assert phases(ledger.undo("run")) == {"run/1": "undone"} and label.text == "screws"


# -- in the middle of it ------------------------------------------------------------------


def test_what_is_wanted_back_while_it_is_made_does_not_stay(ledger: Ledger, shelf: Shelf) -> None:
    """The effect asks the person, and the person says: stop all of it."""

    said: list[Record] = []
    for key in ("run/1", "run/2", "other/1"):
        ledger.do("put", BOLT, key=key)
    shelf.during["do"] = lambda: said.extend(ledger.undo("run"))
    with pytest.raises(TakenBack, match="^run was taken back$"):
        ledger.do("put", BOLT, key="run/3")
    assert list(shelf.things) == ["other/1"]
    assert phases(ledger.records("run")) == dict.fromkeys(("run/1", "run/2", "run/3"), "undone")
    # What it said in the middle was true then.
    assert phases(tuple(said)) == {"run/3": "open", "run/2": "made", "run/1": "made"}
    assert all(step.wanted_back for step in said)
    assert {step.trouble for step in said} == {"it is taken back as soon as the step at hand is through"}


def test_a_signal_may_take_back_the_step_at_hand(ledger: Ledger, shelf: Shelf) -> None:
    def stop(*_: object) -> None:
        ledger.undo("run")
        raise SystemExit(1)

    ledger.do("put", BOLT, key="run/1")
    before = signal.signal(signal.SIGUSR1, stop)
    try:
        shelf.during["answer"] = lambda: os.kill(os.getpid(), signal.SIGUSR1)
        # It leaves the program, and leaves nothing behind.
        with pytest.raises(SystemExit):
            ledger.do("put", BOLT, key="run/2")
    finally:
        signal.signal(signal.SIGUSR1, before)
    assert shelf.things == {} and set(phases(ledger.records()).values()) == {"undone"}


def test_if_it_cannot_go_whoever_made_it_hears_that(ledger: Ledger, shelf: Shelf) -> None:
    shelf.during["do"] = lambda: ledger.undo("run")
    shelf.fails["undo"] = PermissionError("the shelf is locked")
    with pytest.raises(TakenBack, match="run/1 still stands: the shelf is locked$"):
        ledger.do("put", BOLT, key="run/1")
    assert [(r.phase, r.wanted_back) for r in ledger.records()] == [("made", True)]
    # Nobody tries again before somebody asks.
    tried = shelf.calls.count("undo")
    ledger.do("put", BOLT, key="other/1")
    assert shelf.calls.count("undo") == tried


def test_an_effect_may_use_the_ledger_but_not_for_itself(ledger: Ledger, shelf: Shelf) -> None:
    shelf.during["do"] = lambda: ledger.do("put", BOLT, key="run/inner")
    ledger.do("put", BOLT, key="run/outer")
    assert list(shelf.things) == ["run/inner", "run/outer"]
    shelf.during["do"] = lambda: ledger.do("put", BOLT, key="run/3")
    with pytest.raises(LedgerError, match="run/3 is being made right now"):
        ledger.do("put", BOLT, key="run/3")
    assert shelf.calls.count("answer") == 2


def test_what_is_asked_back_waits_for_the_whole_step(ledger: Ledger, shelf: Shelf) -> None:
    seen: list[list[str]] = []

    def stop_and_go_on() -> None:
        ledger.undo("run")
        ledger.do("put", BOLT, key="other/1")
        seen.append(sorted(shelf.things))

    ledger.do("put", BOLT, key="run/1")
    shelf.during["do"] = stop_and_go_on
    with pytest.raises(TakenBack):
        ledger.do("put", BOLT, key="run/2")
    assert seen == [["other/1", "run/1"]] and list(shelf.things) == ["other/1"]


def test_an_undo_may_ask_for_more_and_still_comes_to_an_end(ledger: Ledger, shelf: Shelf) -> None:
    def ask_for_more() -> None:
        shelf.during["undo"] = ask_for_more
        for name in ("run", "other", "run/2"):
            ledger.undo(name)

    for key in ("run/1", "run/2", "other/1"):
        ledger.do("put", BOLT, key=key)
    shelf.during["undo"] = ask_for_more
    shelf.fails["undo"] = PermissionError("the shelf is locked")
    assert phases(ledger.undo("run")) == {"run/2": "made", "run/1": "made"}
    shelf.fails.clear()
    assert phases(ledger.undo("run")) == {"run/2": "undone", "run/1": "undone"}
    assert shelf.things == {}


def _at_the_same_time(work: Callable[[], object]) -> threading.Thread:
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


@pytest.mark.parametrize("becomes", ["undone", "left"])
def test_threads_take_turns_and_nobody_has_to_wait_to_say_stop(
    ledger: Ledger, shelf: Shelf, becomes: str
) -> None:
    """Somebody stops a run while its agent is in the middle of a step that takes long."""

    ledger.do("put", BOLT, key="run/1")
    half_way, go_on = threading.Event(), threading.Event()
    heard: list[object] = []

    def slowly() -> None:
        half_way.set()
        assert go_on.wait(30)
        if becomes == "left":
            shelf.things["run/2"] = "a bird has nested here"

    def step() -> None:
        try:
            heard.append(ledger.do("put", BOLT, key="run/2"))
        except TakenBack as stopped:
            heard.append(type(stopped))

    shelf.during["answer"] = slowly
    agent = _at_the_same_time(step)
    assert half_way.wait(30)
    cancel = _at_the_same_time(lambda: heard.append(phases(ledger.undo("run"))))
    while not all(record.wanted_back for record in ledger.records()):
        cancel.join(0.01)
    # It is written down, and everybody can read that, although the step still hangs.
    assert cancel.is_alive() and phases(ledger.records()) == {"run/1": "made", "run/2": "open"}
    go_on.set()
    agent.join(30)
    cancel.join(30)
    assert heard == [TakenBack, {"run/2": becomes, "run/1": "undone"}]
    assert list(shelf.things) == ([] if becomes == "undone" else ["run/2"])
    # The agent has taken its own step back, so nobody has to ask again whose it is.
    assert shelf.calls.count("look") == 2


# -- opening it again -------------------------------------------------------------


def test_the_next_process_goes_on_where_this_one_stopped(tmp_path: Path, shelf: Shelf) -> None:
    with Ledger(tmp_path / "effects.db") as ledger:
        ledger.effect("put")(shelf)
        ledger.do("put", BOLT, key="run/1")
        ledger.undo("old")
    with Ledger(tmp_path / "effects.db") as ledger:
        # A step of a kind it was not taught yet cannot be undone, and is not lost.
        (stuck,) = ledger.undo("run")
        assert stuck.phase == "made" and "'put'" in stuck.trouble
        ledger.effect("put")(shelf)
        assert phases(ledger.undo("run")) == {"run/1": "undone"}
        with pytest.raises(TakenBack):
            ledger.do("put", BOLT, key="old/1")


def test_one_process_at_a_time(tmp_path: Path) -> None:
    with Ledger(tmp_path / "effects.db"), pytest.raises(LedgerError, match="in use"):
        Ledger(tmp_path / "effects.db")
    Ledger(tmp_path / "effects.db").close()


def test_a_disk_that_knows_no_locks_is_not_taken_for_a_ledger_in_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object) -> None:
        raise OSError(errno.ENOTSUP, "Operation not supported")

    monkeypatch.setattr(fcntl, "flock", refuse)
    with pytest.raises(LedgerError, match="effects.db .*not supported"):
        Ledger(tmp_path / "effects.db")


def test_a_closed_ledger_says_so(ledger: Ledger) -> None:
    ledger.close()
    ledger.close()
    for ask in (ledger.records, lambda: ledger.undo("run"), lambda: ledger.do("put", 1, key="a")):
        with pytest.raises(LedgerError, match="closed"):
            ask()


def _theirs(path: Path, *statements: str) -> bytes:
    db = sqlite3.connect(path)
    for statement in statements:
        db.execute(statement)
    db.close()
    return path.read_bytes()


@pytest.mark.parametrize(
    "statements",
    [
        ["CREATE TABLE customers (id INTEGER)"],
        ["CREATE TABLE steps (id INTEGER, key TEXT)"],
        ["PRAGMA user_version = 7"],
        ["PRAGMA application_id = 7"],
    ],
)
def test_the_file_of_another_program_is_not_touched(tmp_path: Path, statements: list[str]) -> None:
    path = tmp_path / "app.db"
    before = _theirs(path, *statements)
    heard = []
    for _ in range(2):
        # Nobody holds it afterwards, although the error is still at hand.
        with pytest.raises(LedgerError, match="belongs to another program") as error:
            Ledger(path)
        heard.append(error)
    assert path.read_bytes() == before


def test_a_ledger_from_another_time_is_not_touched(tmp_path: Path) -> None:
    path = tmp_path / "effects.db"
    Ledger(path).close()
    before = _theirs(path, "PRAGMA user_version = 7")
    with pytest.raises(LedgerError, match="another version"):
        Ledger(path)
    assert path.read_bytes() == before


def test_a_file_that_was_cut_short_is_not_taken_for_a_shorter_story(tmp_path: Path) -> None:
    path, copy = tmp_path / "effects.db", tmp_path / "copy.db"
    with Ledger(path) as ledger:
        ledger.undo("run")
    whole = path.read_bytes()
    for size in range(100, len(whole), 500):
        copy.write_bytes(whole[:size])
        with pytest.raises(LedgerError, match=r"copy\.db"):
            Ledger(copy)


def test_what_is_no_place_for_a_ledger_is_refused(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("this is not a database, " * 100)
    for path in (tmp_path / "notes.txt", tmp_path, tmp_path / "no" / "such.db", ":memory:", ""):
        with pytest.raises(LedgerError):
            Ledger(path)


def test_every_answer_is_on_the_disk_and_in_one_file(ledger: Ledger, tmp_path: Path) -> None:
    ask = {"journal_mode": "delete", "synchronous": 3, "fullfsync": 1}
    for name, wanted in ask.items():
        assert ledger._file.run(f"PRAGMA {name}") == [(wanted,)]
    ledger.do("put", BOLT, key="run/1")
    # The lock is empty. Whoever takes the other file along has everything.
    assert {p.name for p in tmp_path.iterdir()} == {"effects.db", "effects.db.lock"}
    assert (tmp_path / "effects.db.lock").read_bytes() == b""
    with sqlite3.connect(tmp_path / "effects.db") as copy:
        assert copy.execute("SELECT key, phase FROM steps").fetchall() == [("run/1", "made")]


# -- being taught -------------------------------------------------------------------


def test_a_class_is_used_through_one_instance(tmp_path: Path) -> None:
    with Ledger(tmp_path / "effects.db") as ledger:

        @ledger.effect("put")
        class Put(Shelf):
            pass

        assert isinstance(Put, type)
        assert ledger.do("put", BOLT, key="run/1").phase == "made"
        with pytest.raises(ValueError, match="already"):
            ledger.effect("put")(Put())


def test_a_function_that_returns_an_effect_will_do(ledger: Ledger) -> None:
    ledger.effect("push")(lambda: Shelf())
    assert ledger.do("push", BOLT, key="run/1").phase == "made"


def test_an_effect_that_cannot_work_is_refused_at_once(ledger: Ledger) -> None:
    class Later(Shelf):
        async def find(self, args: Any, key: str) -> Any:
            return None

    with pytest.raises(TypeError, match=r"find\(\) of 'later' is asynchronous"):
        ledger.effect("later")(Later)
    with pytest.raises(TypeError, match=r"the effect 'half' has no do\(\)"):
        ledger.effect("half")(lambda: object())  # type: ignore[arg-type,return-value]


def test_a_find_that_sees_nothing_is_noticed_on_the_first_day(ledger: Ledger) -> None:
    class Hasty(Shelf):
        def find(self, args: Any, key: str) -> Any:
            return None

    ledger.effect("hasty")(Hasty)
    for key in ("run/1", "run/2"):
        with pytest.raises(LedgerError, match=f"{key} was made, but find.. of 'hasty' does not see it"):
            ledger.do("hasty", BOLT, key=key)
    # It is known what was made. That is what a crash would have lost.
    assert phases(ledger.records()) == {"run/1": "made", "run/2": "made"}


def test_a_find_is_tried_once_and_not_blamed_for_the_weather(ledger: Ledger, shelf: Shelf) -> None:
    shelf.fails["find"] = ConnectionError("no line")
    assert ledger.do("put", BOLT, key="run/1").phase == "made"
    shelf.fails.clear()
    for key in ("run/2", "run/3", "run/4"):
        ledger.do("put", BOLT, key=key)
    assert shelf.calls.count("find") == 2


def test_an_agent_on_an_event_loop_uses_a_thread(ledger: Ledger, shelf: Shelf) -> None:
    async def agent() -> Record:
        return await asyncio.to_thread(ledger.do, "put", BOLT, key="run/1")

    assert asyncio.run(agent()).phase == "made" and shelf.things == {"run/1": BOLT}
