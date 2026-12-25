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
    OWN_DAYS_MS,
    MacInfo,
    Pause,
    Quiet,
    Shared,
    Written,
    goal_key,
)
from cortex.link.stamps import MAX_APART_MS, Daytime, HybridClock, Instant, Stamp

MACS = ("book", "studio", "mini")


def _stamp(rng: random.Random) -> Stamp:
    return Stamp(rng.randrange(6), rng.randrange(2), rng.choice(MACS))


def _change(rng: random.Random) -> Shared:
    """A small change of any kind, with names that often collide."""

    name = f"n{rng.randrange(4)}"
    # A name is only ever written once, so its contents follow from the name.
    until = None if name == "n0" else 1_000 * int(name[1:])
    at, first = _stamp(rng), rng.randrange(5)
    return rng.choice(
        [
            Shared(pauses={name: Pause("pause", 0, until)}),
            Shared(lifted={name: rng.randrange(5)}),
            Shared(goal=Written(f"goal {at}", at)),
            Shared(goals={(name, at.wall_ms): f"{name} in other letters {at.tick}"}),
            Shared(week=Written({"monday": ((at.wall_ms, 9), (10 + at.tick, 24))}, at)),
            # Never written twice in life. If it ever were, all must still agree.
            Shared(sessions={name: {"started_at": int(name[1:]), "ended_at": rng.randrange(1, 4)}}),
            Shared(forgotten={(first, first + rng.randrange(1, 3)): rng.randrange(5)}),
            Shared(stretches={(rng.choice(MACS), rng.randrange(3)): rng.randrange(9)}),
            Shared(marks={(rng.choice(MACS), rng.randrange(3)): "suggestion"}),
            Shared(spent={(rng.choice(MACS), rng.randrange(3)): rng.randrange(50)}),
            Shared(revoked={("handoff", name): rng.randrange(5)}),
            Shared(limits={name: Written(at.tick or None, at)}),
            Shared(macs={rng.choice(MACS): Written(MacInfo(f"Mac {at}"), at)}),
            Shared(left={rng.choice(MACS): rng.randrange(5)}),
            Shared(cleared={rng.choice(MACS): rng.randrange(5)}),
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
        half, rest = a.halves()
        assert half.merge(rest) == a


def test_lifting_a_pause_does_not_lift_one_it_never_saw() -> None:
    before = Shared(pauses={"p1": Pause("pause", 0)})
    lifted_here = before.merge(Shared(lifted={"p1": 10}))
    paused_there = before.merge(Shared(pauses={"p2": Pause("pause", 9)}))
    both = lifted_here.merge(paused_there)
    assert set(both.standing()) == {"p2"}


def test_a_higher_version_number_alone_would_have_lost_that_pause() -> None:
    """Why pauses are not a register in which the highest version wins."""

    # The studio pauses once. The book, out of touch, pauses and resumes twice,
    # so its counter runs ahead although it has never heard of that pause.
    studio, book = (5, "paused"), (8, "running")
    assert max(studio, book)[1] == "running"

    here = Shared(pauses={"b1": Pause("pause", 1), "b2": Pause("pause", 3)})
    here = here.merge(Shared(lifted={"b1": 2, "b2": 4}))
    there = Shared(pauses={"s1": Pause("pause", 2)})
    assert set(here.merge(there).standing()) == {"s1"}


def test_several_pauses_amount_to_the_strictest_and_the_longest() -> None:
    pauses = [Pause("pause", 5, 100, by="book"), Pause("quiet", 7, 300, by="studio")]
    quiet = Quiet.of(pauses)
    assert quiet is not None
    assert (quiet.kind, quiet.until, quiet.by) == ("pause", 300, "book")
    later = Quiet.of(pause for pause in pauses if pause.covers(299))
    assert later is not None and later.kind == "quiet"
    assert Quiet.of(pause for pause in pauses if pause.covers(300)) is None


def test_the_same_goal_typed_twice_is_one_goal() -> None:
    here = Shared(goals={(goal_key("Write thesis"), 1): "Write thesis"})
    there = Shared(goals={(goal_key(" write  THESIS "), 2): "write thesis"})
    assert {key for key, _ in here.merge(there).goals} == {"write thesis"}


NIGHT = 200 * DAY_MS


def a_day(number: int, *, mac: str = "book", goal: str = "") -> Shared:
    """All that somebody has done on one day, from an hour after its beginning on."""

    at = NIGHT + number * DAY_MS + HOUR_MS
    goal = goal or f"goal of day {number}"
    return Shared(
        goal=Written(goal, Stamp(at, 0, mac)), goals={(goal_key(goal), at): goal},
        sessions={f"{mac}-{number}": {"started_at": at, "ended_at": at + 9, "goal": goal}},
        stretches={(mac, at): at + 9}, marks={(mac, at + 5): "suggestion"},
        spent={(mac, at // HOUR_MS): 7},
    )  # fmt: skip


def without_day(number: int, *, at: int = NIGHT) -> Shared:
    first = NIGHT + number * DAY_MS
    return Shared(forgotten={(first, first + DAY_MS): at})


def test_a_day_is_forgotten_with_all_its_words_and_the_days_beside_it_stay_whole() -> None:
    three = a_day(1).merge(a_day(2)).merge(a_day(3))
    left = three.merge(without_day(2))
    assert "day 2" not in repr(left) + repr(shared_json.to_json(left))
    assert left.goal == a_day(3).goal
    beside = a_day(1).merge(a_day(3))
    assert left.without(without_day(2)).without(a_day(2)) == beside
    # What it has cost is a number, and the limit of the day counts on it.
    assert left.spent.keys() == three.spent.keys()


def test_a_goal_of_that_day_stays_if_it_was_named_on_another_one_too() -> None:
    twice = a_day(1, goal="Thesis").merge(a_day(2, goal="thesis"))
    left = twice.merge(without_day(2))
    assert [*left.goals.values()] == ["Thesis"]
    assert left.goal is not None and left.goal.value is None, "nobody has named it since"


def test_an_older_goal_that_arrives_late_is_not_the_latest_because_that_one_was_forgotten() -> None:
    older, latest = a_day(1, mac="studio"), a_day(2)
    one = older.merge(latest).merge(without_day(2))
    other = latest.merge(without_day(2)).merge(older)
    assert one == other and one.goal == Written(None, Stamp(latest.goal.at.wall_ms, 0, "book"))


def test_what_a_mac_tells_of_that_day_months_later_does_not_come_in() -> None:
    here, asked = a_day(1).merge(without_day(2)), NIGHT + 3 * DAY_MS
    for months in range(6):
        now = asked + months * 30 * DAY_MS
        here = here.prune(now)
        assert here.merge(a_day(2, mac="studio")).sessions.keys() == here.sessions.keys(), months
    # By then nobody keeps anything of that time, wherever they were.
    assert not here.prune(NIGHT + 3 * DAY_MS + OWN_DAYS_MS + 1).forgotten


def test_two_days_that_touch_and_the_same_day_twice_amount_to_one_stretch_without_a_gap() -> None:
    days = [a_day(number) for number in range(5)]
    together = without_day(1, at=3).merge(without_day(2, at=5))
    again = without_day(2, at=4).merge(without_day(1, at=9))
    one = other = Shared()
    for day in days:
        one, other = one.merge(day), other.merge(day)
    one, other = one.merge(together).merge(again), other.merge(again).merge(together)
    assert one == other and one.sessions.keys() == {"book-0", "book-3", "book-4"}


def test_of_a_stay_that_goes_beyond_a_forgotten_day_the_rest_is_left() -> None:
    first = NIGHT + 2 * DAY_MS
    late = Shared(
        stretches={("book", first - 9): first + HOUR_MS},
        sessions={"late": {"started_at": first - 9, "ended_at": first + HOUR_MS}},
    )
    assert late.merge(without_day(2)).without(without_day(2)) == late, "it began before that"
    for notes in (without_day(1), Shared(cleared={"studio": first})):
        left = late.merge(notes)
        assert left.stretches == {("book", first): first + HOUR_MS}
        assert left.sessions == {"late": {"started_at": first, "ended_at": first + HOUR_MS}}
        assert left == notes.merge(late) == left.merge(late)
    assert not late.merge(Shared(cleared={"studio": first + HOUR_MS})).stretches


def test_what_happens_now_is_kept_also_by_a_clock_that_is_behind() -> None:
    state = Shared(cleared={"book": 100}, forgotten={(120, 200): 1, (150, 250): 1, (300, 400): 1})
    assert [state.after_what_is_forgotten(at) for at in (50, 110, 130, 199, 250, 350, 400)] == [
        100, 110, 250, 250, 250, 400, 400,
    ]  # fmt: skip


def test_clearing_the_past_also_forgets_what_arrives_late() -> None:
    cleared = Shared(cleared={"book": 100}).merge(
        Shared(goals={("old", 50): "Old"}, stretches={("book", 1): 99})
    )
    assert not cleared.goals and not cleared.stretches
    late = Shared(
        sessions={"s": {"ended_at": 90}, "t": {"ended_at": 110}},
        goals={("new", 120): "New"},
        marks={("studio", 99): "suggestion", ("studio", 100): "suggestion"},
    )
    together = cleared.merge(late)
    assert set(together.sessions) == {"t"}
    assert [*together.goals.values()] == ["New"]
    assert set(together.marks) == {("studio", 100)}


def test_a_withdrawal_counts_wherever_the_permission_was_given() -> None:
    here = Shared(revoked={("handoff", "w1"): 100})
    knew_of = here.withdrawals("handoff")
    assert here.withdrawals("handoff") <= knew_of
    # Withdrawn again on a Mac whose clock is far behind.
    there = Shared(revoked={("handoff", "w2"): 5, ("diagnostics", "w3"): 5})
    assert not here.merge(there).withdrawals("handoff") <= knew_of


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
        goals={("old", now - KEEP_MS - 1): "Old", ("new", now): "New"},
    )
    together = a.merge(b).prune(now)
    assert together == a.prune(now).merge(b.prune(now))
    assert set(together.sessions) == {"y"} and not together.pauses and not together.marks
    assert together.spent_since(0) == 6
    assert set(together.goals.values()) == {"New"}


def test_what_the_person_asked_for_does_not_wait_with_the_rest() -> None:
    change = Shared(
        pauses={"p": Pause("pause", 1_000, 2_000)}, revoked={("handoff", "w"): 1},
        goal=Written("write", Stamp(1, 0, "book")), marks={("book", 5): "suggestion"},
    )
    urgent, rest = change.urgent()
    assert set(urgent.pauses) == {"p"} and urgent.revoked and not urgent.goal and not urgent.marks
    assert rest.goal and rest.marks and not rest.pauses
    assert urgent.merge(rest) == change
    assert urgent.postponed(500).pauses["p"] == Pause("pause", 1_500, 2_500)


def test_a_date_that_has_not_come_is_put_right() -> None:
    now, limit, wrong = 1_000 * HOUR_MS, 1_000 * HOUR_MS + 5, 9_000 * HOUR_MS
    change = Shared(
        pauses={"p": Pause("pause", wrong, wrong + 60), "q": Pause("pause", now - 9, now + 9)},
        lifted={"o": wrong},
        goal=Written("write", Stamp(wrong, 0, "book")),
        week=Written({"monday": ((9, 11),)}, Stamp(wrong + 1, 0, "book")),
        goals={("kept", 3): "kept", ("write", wrong): "write"},
        sessions={"s": {"ended_at": wrong}, "t": {"ended_at": now}},
        forgotten={(5, 9): wrong, (now - 7, wrong): 3, (wrong, wrong + 9): wrong},
        stretches={("book", now - 5): wrong, ("book", wrong): wrong + 1},
        marks={("book", wrong): "suggestion"},
        spent={("book", 9_000): 1, ("book", 1_000): 2},
        cleared={"book": wrong},
    )
    assert change.latest_date() > limit
    clock = HybridClock("book")
    right = change.redated(now, now + 2, limit, lambda: clock.stamp(now))
    assert right.latest_date() <= limit
    assert right.pauses == {"p": Pause("pause", now, now + 60), "q": Pause("pause", now - 9, now + 9)}
    assert right.lifted == {"o": now} and right.cleared == {"book": now + 2}
    assert right.goal == Written("write", Stamp(now, 0, "book"))
    assert right.week == Written({"monday": ((9, 11),)}, Stamp(now, 1, "book"))
    assert right.goals == {("kept", 3): "kept", ("write", now): "write"}
    assert right.forgotten == {(5, 9): now, (now - 7, now + 2): 3}, "and not what is still to come"
    assert set(right.sessions) == {"t"} and not right.marks
    assert right.stretches == {("book", now - 5): now} and right.spent == {("book", 1_000): 2}


def test_taking_back_a_change_leaves_what_others_wrote() -> None:
    theirs = Shared(goal=Written("theirs", Stamp(9, 0, "studio")), pauses={"q": Pause("pause", 1)})
    mine = Shared(goal=Written("mine", Stamp(5, 0, "book")), pauses={"p": Pause("pause", 2)})
    assert theirs.merge(mine).without(mine) == theirs


def test_a_reply_is_stamped_after_what_it_answers() -> None:
    behind = HybridClock("book")
    question = Stamp(10_000, 3, "studio")
    behind.witness(question)
    assert behind.stamp(9_001) > question
    assert behind.stamp(20_000) == Stamp(20_000, 0, "book")
    assert question < behind.next_to_all() < Stamp(10_000, 5, "book")


def test_stamps_never_repeat_or_run_backwards() -> None:
    clock = HybridClock("book")
    made = [clock.stamp(wall) for wall in (5, 5, 4, 9, 1, 9)]
    assert made == sorted(set(made))
    again = HybridClock("book", last=clock.last)
    assert again.stamp(0) > made[-1]


def test_a_mac_set_to_next_year_does_not_win_for_ever() -> None:
    clock, ahead = HybridClock("book"), Stamp(365 * DAY_MS, 0, "studio")
    clock.witness(ahead)
    assert clock.stamp(1_000) > ahead
    with pytest.raises(ValueError, match="malformed"):
        Stamp.from_json([1 << 53, 0, "studio"])


def test_only_stamps_that_nobody_has_seen_can_be_taken_back() -> None:
    clock = HybridClock("book")
    clock.witness(Stamp(700, 2, "studio"))
    early = clock.stamp(800)
    clock.stamp(365 * DAY_MS)
    clock.turn_back(early)
    assert clock.stamp(0) == Stamp(800, 1, "book")
    clock.turn_back(Stamp(1, 0, "book"))
    assert clock.stamp(0) == Stamp(700, 3, "book")


def test_two_clocks_and_which_of_them_counts() -> None:
    day, noon = Daytime(), 1_900_000_000_000
    assert not day.known() and day.apart(Instant(noon, 50)) == 0
    assert day.earliest(Instant(noon, 50)) == day.latest(Instant(noon, 50)) == noon
    day.ask(Instant(noon, 1_000))
    day.answer(noon + 40, Instant(noon + 100, 1_100))
    assert day.known() and day.apart(Instant(noon + 100, 1_100)) == 0

    tomorrow = Instant(noon + DAY_MS, 2_000)
    assert abs(day.apart(tomorrow) - DAY_MS) < 2_000
    assert day.earliest(tomorrow) < noon + 2_000 and day.latest(tomorrow) == tomorrow.wall_ms
    yesterday = Instant(noon - DAY_MS, 2_000)
    assert abs(day.apart(yesterday) + DAY_MS) < 2_000
    assert day.earliest(yesterday) == yesterday.wall_ms and day.latest(yesterday) > noon


def test_an_answer_that_took_hours_says_little_about_the_time() -> None:
    day, noon, night = Daytime(), 1_900_000_000_000, 8 * HOUR_MS
    day.ask(Instant(noon, 0))
    day.answer(noon + 10, Instant(noon + night, night))
    # It was written right after the question, or just now. Both would be true.
    for wrong in (0, -night, MAX_APART_MS):
        assert day.apart(Instant(noon + night + wrong, night)) == 0
    assert day.apart(Instant(noon + 2 * night, night)) > 0


def test_a_month_of_drift_is_not_a_wrong_clock() -> None:
    day, noon, month = Daytime(), 1_900_000_000_000, 30 * DAY_MS
    day.ask(Instant(noon, 0))
    day.answer(noon, Instant(noon, 0))
    assert day.apart(Instant(noon + month, month + month // 5_000)) == 0


@pytest.mark.parametrize(
    "broken",
    [
        {"pauses": []}, {"pauses": {"p": ["pause", -1, None]}}, {"goal": ["x"]},
        {"goals": {"g": [[1, True]]}}, {"goal": [True, [1, 0, "m"]]}, {"lifted": {"p": True}},
        {"forgotten": {"s": 1}}, {"forgotten": [[1, 2]]}, {"forgotten": [[2, 2, 3]]},
        {"stretches": {"m": [[1]]}}, {"limits": {"money": [1]}}, {"sessions": {"s": 4}},
        {"marks": [["m", 1, "x"]]}, {"cleared": 5}, {"left": {"m": -1}}, {"revoked": [["s", 1]]},
        {"goal": ["x" * 3_000, [1, 0, "m"]]}, {"week": [{"someday": []}, [1, 0, "m"]]},
        {"week": [{"monday": [[11, 9]]}, [1, 0, "m"]]}, {"week": [{"monday": [[9, 25]]}, [1, 0, "m"]]},
        {"week": [{"monday": [[9, 12], [11, 13]]}, [1, 0, "m"]]}, {"week": [[], [1, 0, "m"]]},
        {"week": [{"monday": [[9, 11], [11, 13]]}, [1, 0, "m"]]}, {"week": {"monday": []}},
    ],
)
def test_malformed_contents_are_refused(broken: dict[str, object]) -> None:
    with pytest.raises(shared_json.Unreadable):
        shared_json.from_json(broken)


def test_parts_from_a_newer_cortex_are_reported() -> None:
    assert shared_json.unknown_parts({"goal": None, "playlists": {}}) == {"playlists"}
