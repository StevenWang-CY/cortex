"""Changes merge the same way in any order, and mean what people expect."""

from __future__ import annotations

import random

import pytest

from cortex.link import shared_json
from cortex.link.shared import (
    DAY_MS,
    HORIZON_MS,
    HOUR_MS,
    KEEP_MS,
    MacInfo,
    Pause,
    Shared,
    Written,
    goal_key,
)
from cortex.link.stamps import MAX_AHEAD_MS, ClockTooFarAhead, HybridClock, Stamp

MACS = ("book", "studio", "mini")


def _stamp(rng: random.Random) -> Stamp:
    return Stamp(rng.randrange(6), rng.randrange(2), rng.choice(MACS))


def _change(rng: random.Random) -> Shared:
    """A small change of any kind, with names that often collide."""

    name = f"n{rng.randrange(4)}"
    # A name is only ever written once, so its contents follow from the name.
    until = None if name == "n0" else 1_000 * int(name[1:])
    at = _stamp(rng)
    return rng.choice(
        [
            Shared(pauses={name: Pause("pause", 0, until)}),
            Shared(lifted={name: rng.randrange(5)}),
            Shared(goal=Written(f"goal {at}", at)),
            Shared(goals={name: Written(f"{at}" if at.wall_ms % 2 else None, at)}),
            # Never written twice in life. If it ever were, all must still agree.
            Shared(sessions={name: {"ended_at": rng.randrange(1, 4)}}),
            Shared(forgotten={name: rng.randrange(5)}),
            Shared(stretches={(rng.choice(MACS), rng.randrange(3)): rng.randrange(9)}),
            Shared(marks={(rng.choice(MACS), rng.randrange(3)): "suggestion"}),
            Shared(spent={(rng.choice(MACS), rng.randrange(3)): rng.randrange(50)}),
            Shared(revoked={name: at}),
            Shared(limits={name: Written(at.tick or None, at)}),
            Shared(macs={rng.choice(MACS): Written(MacInfo(f"Mac {at}"), at)}),
            Shared(cleared=rng.randrange(5)),
        ]
    )


def _state(rng: random.Random) -> Shared:
    state = Shared()
    for _ in range(rng.randrange(8)):
        state = state.merge(_change(rng))
    return state


def test_merging_does_not_depend_on_order_or_repetition() -> None:
    rng = random.Random(1978)
    for _ in range(500):
        a, b, c = _state(rng), _state(rng), _state(rng)
        assert a.merge(b) == b.merge(a)
        assert a.merge(b).merge(c) == a.merge(b.merge(c))
        assert a.merge(a) == a
        assert a.merge(b).merge(b) == a.merge(b)
        assert shared_json.from_json(shared_json.to_json(a)) == a


def test_lifting_a_pause_does_not_lift_one_it_never_saw() -> None:
    before = Shared(pauses={"p1": Pause("pause", 0)})
    lifted_here = before.merge(Shared(lifted={"p1": 10}))
    paused_there = before.merge(Shared(pauses={"p2": Pause("pause", 9)}))
    both = lifted_here.merge(paused_there)
    assert set(both.pauses_in_force(11)) == {"p2"}
    assert both.quiet(11) is not None


def test_a_higher_version_number_alone_would_have_lost_that_pause() -> None:
    """Why pauses are not a register in which the highest version wins."""

    # The studio pauses once. The book, out of touch, pauses and resumes twice,
    # so its counter runs ahead although it has never heard of that pause.
    studio, book = (5, "paused"), (8, "running")
    assert max(studio, book)[1] == "running"

    here = Shared(pauses={"b1": Pause("pause", 1), "b2": Pause("pause", 3)})
    here = here.merge(Shared(lifted={"b1": 2, "b2": 4}))
    there = Shared(pauses={"s1": Pause("pause", 2)})
    assert set(here.merge(there).pauses_in_force(9)) == {"s1"}


def test_several_pauses_amount_to_the_strictest_and_the_longest() -> None:
    state = Shared(
        pauses={
            "a": Pause("pause", 5, 100, by="book"),
            "b": Pause("quiet", 7, 300, by="studio"),
        }
    )
    quiet = state.quiet(50)
    assert quiet is not None
    assert (quiet.kind, quiet.until, quiet.by) == ("pause", 300, "book")
    later = state.quiet(299)
    assert later is not None and later.kind == "quiet"
    assert state.quiet(300) is None


def test_the_same_goal_typed_twice_is_one_goal() -> None:
    early, late = Stamp(1, 0, "book"), Stamp(2, 0, "studio")
    here = Shared(goals={goal_key("Write thesis"): Written("Write thesis", early)})
    there = Shared(goals={goal_key(" write  THESIS "): Written("write thesis", late)})
    assert here.merge(there).recent_goals() == ["write thesis"]


def test_forgetting_a_session_wins_over_adding_it_later() -> None:
    forgotten = Shared(forgotten={"s": 5})
    late = Shared(sessions={"s": {"ended_at": 1}})
    assert forgotten.merge(late).visible_sessions() == {}
    assert late.merge(forgotten).visible_sessions() == {}


def test_clearing_the_past_also_forgets_what_arrives_late() -> None:
    cleared = Shared(cleared=100, goals={"old": Written("Old", Stamp(50, 0, "book"))})
    late = Shared(
        sessions={"s": {"ended_at": 90}, "t": {"ended_at": 110}},
        spent={("studio", 0): 7},
        goals={"new": Written("New", Stamp(120, 0, "studio"))},
    )
    together = cleared.merge(late)
    assert set(together.visible_sessions()) == {"t"}
    assert together.recent_goals() == ["New"]
    assert set(together.prune(200).sessions) == {"t"}


def test_pruning_agrees_on_every_mac() -> None:
    now = 200 * DAY_MS
    a = Shared(
        pauses={"old": Pause("pause", 0, 10), "endless": Pause("pause", 0)},
        lifted={"endless": now - HORIZON_MS - 1},
        sessions={"x": {"ended_at": now - KEEP_MS - 1}, "y": {"ended_at": now}},
        spent={("book", 5): 5, ("book", now // HOUR_MS): 6},
    )
    b = Shared(
        stretches={("book", 1): 2, ("book", now): now + 5},
        marks={("book", 1): "suggestion"},
        goals={f"g{n}": Written(f"g{n}", Stamp(n, 0, "studio")) for n in range(80)},
    )
    together = a.merge(b).prune(now)
    assert together == a.prune(now).merge(b.prune(now))
    assert set(together.sessions) == {"y"} and not together.pauses and not together.marks
    assert together.spent_since(0) == 6
    assert len(together.goals) == 50 and "g79" in together.goals


def test_a_reply_is_stamped_after_what_it_answers() -> None:
    behind = HybridClock("book")
    question = Stamp(10_000, 3, "studio")
    behind.witness(question, wall_ms=9_000)
    assert behind.stamp(9_001) > question
    assert behind.stamp(20_000) == Stamp(20_000, 0, "book")


def test_stamps_never_repeat_or_run_backwards() -> None:
    clock = HybridClock("book")
    made = [clock.stamp(wall) for wall in (5, 5, 4, 9, 1, 9)]
    assert made == sorted(set(made))
    again = HybridClock("book", last=clock.last)
    assert again.stamp(0) > made[-1]


def test_a_mac_set_to_next_year_is_refused() -> None:
    clock = HybridClock("book")
    with pytest.raises(ClockTooFarAhead) as error:
        clock.witness(Stamp(1_000 + MAX_AHEAD_MS + 1, 0, "studio"), wall_ms=1_000)
    assert error.value.ahead_ms == MAX_AHEAD_MS + 1
    assert clock.stamp(1_000) == Stamp(1_000, 0, "book")


@pytest.mark.parametrize(
    "broken",
    [
        {"pauses": []}, {"pauses": {"p": ["pause", -1, None]}}, {"goal": ["x"]},
        {"goals": {"g": [True, [1, 0, "m"]]}}, {"lifted": {"p": True}},
        {"stretches": {"m": [[1]]}}, {"limits": {"money": [1]}}, {"sessions": {"s": 4}},
        {"marks": [["m", 1, "x"]]}, {"cleared": -1},
        {"goal": ["x" * 3_000, [1, 0, "m"]]},
    ],
)
def test_malformed_contents_are_refused(broken: dict[str, object]) -> None:
    with pytest.raises(shared_json.Unreadable):
        shared_json.from_json(broken)


def test_parts_from_a_newer_cortex_are_reported() -> None:
    assert shared_json.unknown_parts({"goal": None, "playlists": {}}) == {"playlists"}
