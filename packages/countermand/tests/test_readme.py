"""The examples in the README do what the text around them says."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace
from typing import Any

import pytest

from countermand import Ledger, TakenBack

README = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
TICKET, LOOP, REST, PRIORITY = re.findall(r"```python\n(.*?)```", README, re.DOTALL)
OPEN_TICKET = dedent(TICKET.partition("as ledger:")[2].partition("    done =")[0])


class Tracker:
    """The other side: tickets with labels, priorities and comments."""

    def __init__(self) -> None:
        self.tickets: dict[int, dict[str, Any]] = {}
        self.loses_answers = False
        self.is_slow = False
        self.on_its_way: list[Callable[[], object]] = []

    def _answer(self, value: Any) -> Any:
        if self.loses_answers:
            raise ConnectionError("no answer")
        return value

    def open(self, title: str, label: str) -> int:
        if self.is_slow:
            self.is_slow = False
            self.on_its_way.append(lambda: self.open(title, label))
            raise TimeoutError("this takes too long")
        number = 1_207 + len(self.tickets)
        self.tickets[number] = {
            "title": title, "labels": {label}, "open": True, "comments": [], "priority": "low"
        }
        return int(self._answer(number))

    def find_open(self, label: str) -> int | None:
        for number, ticket in self.tickets.items():
            if label in ticket["labels"] and ticket["open"]:
                return number
        return None

    def comments(self, number: int) -> list[str]:
        return list(self.tickets[number]["comments"])

    def close(self, number: int) -> None:
        self.tickets[number]["open"] = False

    def priority(self, number: int) -> Any:
        return self.tickets[number]["priority"]

    def labels(self, number: int) -> set[str]:
        return set(self.tickets[number]["labels"])

    def set_priority(self, number: int, priority: str, add: str = "", remove: str = "") -> None:
        ticket = self.tickets[number]
        ticket["priority"] = priority
        ticket["labels"] = (ticket["labels"] | {add}) - {remove, ""}
        self._answer(None)

    def all_open(self) -> list[int]:
        return [number for number, ticket in self.tickets.items() if ticket["open"]]


@pytest.fixture
def tracker() -> Tracker:
    return Tracker()


@pytest.fixture
def ledger(tmp_path: Path, tracker: Tracker) -> Iterator[Ledger]:
    with Ledger(tmp_path / "effects.db") as ledger:
        _teach(ledger, tracker)
        yield ledger


def _teach(ledger: Ledger, tracker: Tracker) -> None:
    for effect in (OPEN_TICKET, PRIORITY):
        exec(effect, {"tracker": tracker, "ledger": ledger})


def test_a_ticket_is_opened_and_closed_again(
    tmp_path: Path, tracker: Tracker, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    exec(TICKET, {"tracker": tracker})
    assert capsys.readouterr().out.split() == ["opened", "1207", "run-42/step-3", "undone"]
    assert list(tracker.tickets) == [1_207] and not tracker.all_open()


def _run_an_agent(ledger: Ledger, hears: Any, *titles: str) -> None:
    calls = [SimpleNamespace(id=title, tool="open-ticket", args={"title": title}) for title in titles]
    agent = SimpleNamespace(calls=lambda: calls, hears=hears)
    exec(LOOP, {"agent": agent, "ledger": ledger, "TakenBack": TakenBack, "run": "run"})


def test_an_agent_that_is_cancelled_stops_at_its_next_step(ledger: Ledger, tracker: Tracker) -> None:
    heard = []

    def hears(call: str, answer: Any) -> None:
        heard.append(call)
        if call == "b":
            ledger.undo("run")

    _run_an_agent(ledger, hears, "a", "b", "c", "d")
    assert heard == ["a", "b"] and len(tracker.tickets) == 2 and not tracker.all_open()


def test_an_answer_that_got_lost_is_found(ledger: Ledger, tracker: Tracker) -> None:
    heard: dict[str, Any] = {}
    tracker.loses_answers = True
    _run_an_agent(ledger, heard.__setitem__, "a", "b")
    assert heard == {"a": 1_207, "b": 1_208} and len(tracker.tickets) == 2


@pytest.mark.parametrize("asks_again", [True, False])
def test_a_request_that_takes_too_long_is_found_later(
    ledger: Ledger, tracker: Tracker, asks_again: bool
) -> None:
    heard: dict[str, Any] = {}
    tracker.is_slow = True
    _run_an_agent(ledger, heard.__setitem__, "a")
    assert isinstance(heard["a"], TimeoutError)
    assert [step.phase for step in ledger.records()] == ["open"] and not tracker.tickets
    tracker.on_its_way.pop()()
    if asks_again:
        _run_an_agent(ledger, heard.__setitem__, "a")
        assert heard["a"] == 1_207 and len(tracker.tickets) == 1
    ledger.undo("run")
    assert len(tracker.tickets) == 1 and not tracker.all_open()


def test_the_next_process_finishes_what_somebody_had_asked_for(
    tmp_path: Path, tracker: Tracker, monkeypatch: pytest.MonkeyPatch
) -> None:
    def dies(number: int) -> None:
        raise KeyboardInterrupt

    path = tmp_path / "effects.db"
    with Ledger(path) as ledger, monkeypatch.context() as patch:
        _teach(ledger, tracker)
        for key in ("run/1", "run/2", "another/1"):
            ledger.do("open-ticket", {"title": key}, key=key)
        patch.setattr(tracker, "close", dies)
        with pytest.raises(KeyboardInterrupt):
            ledger.undo("run")
    with Ledger(path) as ledger:
        _teach(ledger, tracker)
        assert len(tracker.all_open()) == 3
        exec(REST, {"ledger": ledger})
        assert tracker.all_open() == [1_209]
        assert not any(step.wanted_back for step in ledger.records())


def test_what_was_there_before_comes_back_although_the_answer_got_lost(
    ledger: Ledger, tracker: Tracker
) -> None:
    ticket = tracker.open("Disk is full", label="somebody else")
    tracker.loses_answers = True
    ledger.do("set-priority", {"ticket": ticket, "priority": "high"}, key="run/1")
    assert tracker.priority(ticket) == "high"
    assert [step.phase for step in ledger.undo("run")] == ["undone"]
    assert (tracker.priority(ticket), tracker.labels(ticket)) == ("low", {"somebody else"})


def test_a_priority_that_somebody_has_changed_since_stays(ledger: Ledger, tracker: Tracker) -> None:
    ticket = tracker.open("Disk is full", label="somebody else")
    ledger.do("set-priority", {"ticket": ticket, "priority": "high"}, key="run/1")
    tracker.set_priority(ticket, "urgent")
    assert [step.phase for step in ledger.undo("run")] == ["left"]
    assert tracker.priority(ticket) == "urgent"
