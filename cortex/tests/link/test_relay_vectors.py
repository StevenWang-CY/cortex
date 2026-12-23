"""The contract that holds the relay's translation to the same answers.

``relay/cloudflare`` checks that the translation keeps it. Here it is checked
that the contract is worth keeping: that it says what the reference does now,
that no rule of the reference is missing from it, and that the reference itself
may be built again from its records between any two steps.
"""

from __future__ import annotations

import copy
import json
import sys
from collections.abc import Callable, Mapping
from types import CodeType, FunctionType
from typing import Any, Protocol

import pytest

from cortex.link import roster, wire
from cortex.link.chain import Entry
from cortex.link.meeting import Meeting
from cortex.link.purse import two_purses
from cortex.link.relay import PAGE_CHARS, Outcome, Page, Relay, cut_page
from cortex.link.roster import Roster
from cortex.scripts import generate_relay_vectors as generate
from cortex.tests.simulation.macs import SPACE

CONTRACT: dict[str, Any] = generate.stretch(
    json.loads(generate.CONTRACT.read_text(encoding="ascii"))
)
STORIES = [pytest.param(told, id=told["story"]["name"]) for told in CONTRACT["relay"]]


class Shelf(Protocol):
    """Where a story keeps its records."""

    def load(self) -> dict[str, Any]: ...
    def keep(self, changes: dict[str, Any]) -> None: ...
    def page(self, page: Page) -> str | None: ...
    def everything(self) -> dict[str, Any]: ...


class Memory:
    """Records as text, so that nothing is shared with a relay by accident."""

    def __init__(self) -> None:
        self._records: dict[str, str] = {}

    def load(self) -> dict[str, Any]:
        return self.everything()

    def keep(self, changes: dict[str, Any]) -> None:
        for key, value in changes.items():
            if value is None:
                self._records.pop(key, None)
            else:
                self._records[key] = wire.pack(value)

    def page(self, page: Page) -> str | None:
        return cut_page(generate.entries_after(self.everything(), page), page.n)

    def everything(self) -> dict[str, Any]:
        return {key: json.loads(text) for key, text in self._records.items()}


def tell(told: Mapping[str, Any], shelf: Shelf) -> None:
    """Lead a relay through a story. Before every step it is built again."""

    shelf.keep(told["story"]["stored"])
    lines: dict[str, Any] = {}
    unwatched = True
    for number, step in enumerate(told["steps"]):
        if step["do"] == "restart":
            lines, unwatched = {}, True
            continue
        relay = Relay(
            SPACE, shelf.load(), unwatched=unwatched, absent_ms=told["story"]["absent_ms"],
            nonce=step.get("nonce", "").__str__,
        )
        for name, known in lines.items():
            relay.resume(name, *known)
        if step["do"] == "connect":
            outcome = relay.connect(step["line"], step["audience"])
        elif step["do"] == "say":
            unwatched = unwatched and step["line"] not in lines
            letter = wire.unpack(wire.pack(step["letter"]))
            outcome = relay.receive(step["line"], letter, step["now"])
        else:
            outcome = relay.disconnect(step["line"], step["now"])
        shelf.keep(copy.deepcopy(outcome.keep))
        letters = [shelf.page(page) for page in outcome.pages]
        got = {
            "gives": wire.pack(generate.answer(outcome)),
            "records": generate.digest(shelf.everything()),
            "letters": [text and generate.short_hash(text) for text in letters],
        }
        right = {**step, "letters": step.get("letters", []), "gives": wire.pack(step["gives"])}
        assert got == {name: right[name] for name in got}, f"step {number}: {step}"
        known_now = {name: relay.describe(name) for name in [*lines, step["line"]]}
        lines = {name: known for name, known in known_now.items() if known is not None}


def test_the_contract_is_what_the_relay_answers_now() -> None:
    now = generate.contract()
    assert now == generate.CONTRACT.read_text(encoding="ascii"), (
        "run python -m cortex.scripts.generate_relay_vectors and read the difference"
    )


@pytest.mark.parametrize("told", STORIES)
def test_the_relay_may_be_built_again_between_any_two_steps(told: dict[str, Any]) -> None:
    tell(told, Memory())


def _lines(code: CodeType) -> set[int]:
    """Every line of a function that does something, those of functions in it included."""

    inner = [const for const in code.co_consts if isinstance(const, CodeType)]
    own = {line for _, _, line in code.co_lines() if line is not None and line != code.co_firstlineno}
    return own.union(*map(_lines, inner))


def _walked(files: set[str], run: Callable[[], object]) -> set[tuple[str, int]]:
    """Which lines of these files run."""

    walked: set[tuple[str, int]] = set()

    def trace(frame: Any, event: str, _: Any) -> Any:
        file = frame.f_code.co_filename
        if file not in files:
            return None
        walked.add((file, frame.f_lineno))
        return trace

    before = sys.gettrace()
    sys.settrace(trace)
    try:
        run()
    finally:
        sys.settrace(before)
    return walked


def test_the_stories_walk_every_line_that_decides_something() -> None:
    """Whoever adds a rule has to tell a story in which it matters."""

    rules: list[Any] = [
        *vars(Relay).values(), cut_page, Entry.from_json, Roster.after, Roster._let_in,
        Roster._shut_out, roster._check_form, Meeting.hindrance, Meeting.join, Meeting.leave,
        Meeting.pass_on, wire.unpack, wire.is_id, wire.is_digest,
    ]
    codes = [
        rule.__code__ for rule in (getattr(rule, "__func__", rule) for rule in rules)
        if isinstance(rule, FunctionType)
    ]

    def everything() -> None:
        for told in CONTRACT["relay"]:
            tell(told, Memory())
        generate.meetings()
        generate.frames()
        cut_page(())  # sound records always have something for a page that nobody asked for

    walked = _walked({code.co_filename for code in codes}, everything)
    missing = {
        f"{code.co_filename.rsplit('/', 1)[1]}:{line} {code.co_name}"
        for code in codes for line in _lines(code) if (code.co_filename, line) not in walked
    }
    assert not missing, f"no story reaches {sorted(missing)}"


def test_the_lives_in_the_contract_are_still_what_macs_say() -> None:
    """If not, record new ones with ``--new-lives``."""

    lives = [told for told in CONTRACT["relay"] if told["story"]["name"].startswith("life ")]
    assert len(lives) == len(generate.LIVES)
    steps = [step for told in lives for step in told["steps"]]
    whys = {
        letter["why"] for step in steps
        for _, letter in step.get("gives", {}).get("send", []) if letter["op"] == "refused"
    }
    assert not whys & {"malformed", "unknown"}
    letters = [step["letter"] for step in steps if step["do"] == "say"]
    windows = {letter["window_ms"] for letter in letters if letter["op"] == "share"}
    assert windows == {purse.window_ms for purse in two_purses(request_ceiling=1).values()}


def test_a_life_told_again_is_the_same_life() -> None:
    [life] = generate.behind_glass(lambda: [generate.life(*generate.LIVES[0])])
    told = json.loads(wire.pack({"story": life.to_json(), "steps": life.steps}))
    again = generate.told_again(told)
    assert json.loads(wire.pack({"story": again.to_json(), "steps": again.steps})) == told


def test_no_letter_in_the_contract_is_one_a_mac_could_not_read() -> None:
    for told in CONTRACT["relay"]:
        for step in told["steps"]:
            for _, letter in step.get("gives", {}).get("send", []):
                assert wire.unpack(wire.pack(letter)) == letter


def test_the_contract_stays_small_enough_to_be_read() -> None:
    assert generate.CONTRACT.stat().st_size < 700_000


# -- pages ------------------------------------------------------------------


def test_a_page_is_full_but_never_empty() -> None:
    def cut(*lengths: int) -> tuple[int, bool] | None:
        text = cut_page(wire.pack({"x": "a" * (length - 8)}) for length in lengths)
        if text is None:
            return None
        letter = wire.unpack(text)
        assert letter["op"] == "entries"
        return len(letter["entries"]), letter["more"]

    assert cut() is None
    assert cut(100) == (1, False)
    assert cut(PAGE_CHARS - 100, 100) == (2, False)
    assert cut(PAGE_CHARS - 100, 101) == (1, True)
    assert cut(PAGE_CHARS + 1) == (1, False)
    assert cut(PAGE_CHARS + 1, 10) == (1, True)
    assert cut(10, PAGE_CHARS, 10) == (1, True)


def test_a_question_is_answered_even_if_there_is_nothing_to_say() -> None:
    answer = wire.unpack(cut_page([], 7) or "")
    assert answer == {"op": "entries", "entries": [], "more": False, "n": 7}
    assert wire.unpack(cut_page(['{"x":1}']) or "")["n"] is None


def test_a_page_reads_no_further_than_it_needs_to() -> None:
    entries = iter(['{"x":"%s"}' % ("a" * PAGE_CHARS)] * 5)
    cut_page(entries)
    assert len(list(entries)) == 3


def test_an_outcome_leaves_out_only_what_is_empty() -> None:
    assert generate.answer(Outcome()) == {}
    full = Outcome({"a": None}, [("l", {})], [Page("l", {})], ["l"])
    assert generate.answer(full).keys() == {"keep", "send", "pages", "close"}
