"""What a coordinator may conclude, checked against every case there is.

The decisions are small enough to be enumerated. Where they are not, histories
are shuffled: reports arrive in any order, and the conclusion may not change.
"""

from __future__ import annotations

import random
from collections.abc import Iterable
from itertools import pairwise, permutations, product

import pytest

from countermand.coordinator import (
    AFTER_AN_ANSWER_MS,
    CLOSED,
    LET_GO_AFTER_MS,
    LONGEST_PAUSE_MS,
    LONGEST_STORY_MS,
    LONGEST_UNDO_MS,
    LONGEST_WAIT_MS,
    TRANSITIONS,
    Act,
    Evidence,
    IllegalMove,
    Proof,
    State,
    Told,
    Why,
    balance,
    check,
    conclude,
    forgettable,
    may_stand,
    settle,
    still_asked,
    time_left,
    to_say,
    weigh,
)
from countermand.participant import Moment

DOING = (Proof.MADE, Proof.ALREADY, Proof.UNSURE, Proof.FAILED)
UNDOING = (Proof.GONE, Proof.STUCK)
ENDED = (State.RESTORING, State.RESTORE_FAILED, State.FAILED, State.RESTORED)
"""States after an approval of which nothing is to be left."""


def said(step: str, proof: Proof, *, to: str = "grant", number: int = 1) -> Evidence:
    return Evidence(step, to, number, proof)


def made(steps: Iterable[str]) -> list[Evidence]:
    return [said(step, Proof.MADE) for step in steps]


# -- the life of an offer -----------------------------------------------------


def _reachable(*begin: State) -> set[State]:
    reached: set[State] = set()
    to_visit = list(begin)
    while to_visit:
        state = to_visit.pop()
        if state not in reached:
            reached.add(state)
            to_visit.extend(TRANSITIONS[state])
    return reached


def test_an_offer_can_get_into_every_state_and_out_of_all_but_two() -> None:
    assert _reachable(State.PROPOSED) == set(State)
    assert {state for state in State if not TRANSITIONS[state]} == {State.KEPT, State.ABANDONED}


@pytest.mark.parametrize("current", State)
@pytest.mark.parametrize("target", State)
def test_only_listed_moves_are_legal(current: State, target: State) -> None:
    if target in TRANSITIONS[current]:
        check(current.value, target.value)
    else:
        with pytest.raises(IllegalMove):
            check(current.value, target.value)


def test_nobody_agrees_to_the_same_offer_twice() -> None:
    assert {state for state in State if State.APPLYING in TRANSITIONS[state]} == {State.DELIVERED}
    assert State.DELIVERED not in _reachable(State.APPLYING)


def test_only_what_was_accepted_is_kept() -> None:
    assert {state for state in State if State.KEPT in TRANSITIONS[state]} == {State.APPLIED}


# -- what somebody wants of it ------------------------------------------------

L, A, K, U, G = Act.LEAVE, Act.ABANDON, Act.KEEP, Act.UNDO, Act.GIVE_UP
REASONS = (Why.ASKED, Why.WITHDRAWN, Why.PUT_AWAY, Why.OVER, Why.STOPPING)
TABLE: dict[State, tuple[Act, Act, Act, Act, Act]] = {
    # state               asked, withdrawn, put away, over, stopping
    State.PROPOSED: (A, A, A, A, A),
    State.DELIVERED: (A, A, A, A, A),
    State.APPLYING: (U, U, L, U, U),
    State.APPLIED: (U, U, K, K, L),
    State.RESTORING: (U, L, L, G, L),
    State.RESTORE_FAILED: (U, L, L, L, L),
    State.FAILED: (L, L, L, L, L),
    State.RESTORED: (L, L, L, L, L),
    State.KEPT: (L, L, L, L, L),
    State.ABANDONED: (L, L, L, L, L),
}


@pytest.mark.parametrize("state", State)
@pytest.mark.parametrize("column", range(5))
def test_what_becomes_of_an_offer(state: State, column: int) -> None:
    assert settle(state.value, REASONS[column]) is TABLE[state][column]


def test_an_accepted_change_is_touched_for_two_reasons_only() -> None:
    reasons = {why for why in Why if settle(State.APPLIED, why) is Act.UNDO}
    assert reasons == {Why.ASKED, Why.WITHDRAWN}


def test_every_time_a_person_asks_is_an_undo_of_its_own() -> None:
    """The last one may be old, or nobody had asked for it."""

    something_there = {State.APPLYING, State.APPLIED, State.RESTORING, State.RESTORE_FAILED}
    assert {state for state in State if settle(state, Why.ASKED) is Act.UNDO} == something_there


def test_what_is_closed_is_left_alone() -> None:
    assert {s for s in State if all(settle(s, why) is Act.LEAVE for why in Why)} == CLOSED


def test_every_state_that_is_open_ends_with_its_time() -> None:
    """An undo that failed is the one exception. It is forgotten instead."""

    waits = {state for state in set(State) - CLOSED if settle(state, Why.OVER) is Act.LEAVE}
    assert waits == {State.RESTORE_FAILED}


def test_every_act_is_a_legal_move() -> None:
    leads_to = {
        A: State.ABANDONED, K: State.KEPT, U: State.RESTORING, G: State.RESTORE_FAILED,
    }
    for state, why in product(State, Why):
        target = leads_to.get(settle(state, why))
        if target not in (None, state):
            check(state, target)
    # If nothing may stand, an approval that is given up has simply failed.
    check(State.APPLYING, State.FAILED)


# -- what reports prove -------------------------------------------------------


@pytest.mark.parametrize("claims", list(product([False, True], repeat=5)))
def test_nothing_is_proven_that_nobody_looked_at(claims: tuple[bool, ...]) -> None:
    undo, worked, looked, nothing, perhaps = claims
    proof = weigh(undo=undo, worked=worked, looked=looked, nothing=nothing, perhaps=perhaps)
    assert proof in (UNDOING if undo else DOING)
    if proof in (Proof.MADE, Proof.ALREADY, Proof.GONE):
        assert worked and looked
    if perhaps and not undo:
        assert proof is Proof.UNSURE
    if proof is Proof.MADE:
        assert not nothing


# -- what is there ------------------------------------------------------------


def test_a_proven_undo_outweighs_a_report_that_comes_later() -> None:
    late = [said("tab", Proof.GONE, to="undo"), said("tab", Proof.MADE, number=9)]
    assert balance(late).standing == set() == may_stand(late, ["tab"])


def test_an_undo_that_did_not_work_leaves_the_change_standing() -> None:
    history = [said("tab", Proof.MADE), said("tab", Proof.STUCK, to="undo", number=2)]
    assert balance(history).standing == {"tab"} == may_stand(history, ["tab"])


def test_the_latest_report_counts_not_the_last_to_arrive() -> None:
    newer, older = said("tab", Proof.MADE, number=2), said("tab", Proof.UNSURE, number=1)
    for history in ([newer, older], [older, newer]):
        assert balance(history).made == {"tab": newer}
        assert not balance(history).unsure


@pytest.mark.parametrize("proof", Proof)
def test_whoever_has_said_that_nothing_was_changed_need_not_take_it_back(proof: Proof) -> None:
    goes = proof in (Proof.MADE, Proof.UNSURE, Proof.STUCK)
    assert may_stand([said("tab", proof)], ["tab"]) == ({"tab"} if goes else set())


def test_a_step_nobody_has_reported_may_have_been_made_if_somebody_had_it() -> None:
    assert may_stand([], ["tab"]) == {"tab"}
    assert may_stand([], []) == set()


def test_the_order_of_arrival_never_matters() -> None:
    for seed in range(300):
        chance = random.Random(seed)
        history = [
            said(step, chance.choice(DOING), number=number)
            for step in "abc"
            for number in range(1, chance.randint(1, 4))
        ] + [
            said(step, chance.choice(UNDOING), to="undo", number=number)
            for step in "abc"
            for number in range(1, chance.randint(1, 3))
        ]
        first = _all_conclusions(history)
        for _ in range(5):
            chance.shuffle(history)
            assert _all_conclusions(history) == first


def _all_conclusions(history: list[Evidence]) -> list[object]:
    return [
        balance(history),
        may_stand(history, "abcd"),
        *(conclude(s, history, to=to, steps="abc") for s in State for to in ("grant", "undo")),
    ]


# -- what an approval comes to ------------------------------------------------


@pytest.mark.parametrize("proofs", list(product(DOING, repeat=3)))
def test_an_approval_counts_as_a_whole(proofs: tuple[Proof, ...]) -> None:
    history = [said(step, proof) for step, proof in zip("abc", proofs, strict=True)]
    whole = set(proofs) <= {Proof.MADE, Proof.ALREADY}
    there = set(proofs) & {Proof.MADE, Proof.UNSURE}
    assert conclude(State.APPLYING, history, to="grant", steps="abc") is (
        State.APPLIED if whole else State.RESTORING if there else State.FAILED
    )


def test_nothing_is_decided_while_a_report_is_missing() -> None:
    history = [said("a", Proof.FAILED)]
    assert conclude(State.APPLYING, history, to="grant", steps="ab") is None
    assert conclude(State.APPLYING, history, to="another", steps="a") is None
    assert conclude(State.RESTORING, history, to="undo", steps="a") is None


# -- what an undo comes to ----------------------------------------------------


@pytest.mark.parametrize("proofs", list(product(UNDOING, repeat=2)))
@pytest.mark.parametrize("state", [State.RESTORING, State.RESTORE_FAILED])
def test_undone_means_that_every_step_is_gone(state: State, proofs: tuple[Proof, ...]) -> None:
    history = [said("a", Proof.MADE), said("b", Proof.UNSURE)]
    history += [said(step, p, to="undo") for step, p in zip("ab", proofs, strict=True)]
    assert conclude(state, history, to="undo", steps="ab") is (
        State.RESTORE_FAILED if Proof.STUCK in proofs else State.RESTORED
    )


def test_an_undo_reported_again_after_it_failed_counts() -> None:
    history = [
        said("a", Proof.MADE),
        said("a", Proof.STUCK, to="undo", number=2),
        said("a", Proof.GONE, to="undo", number=3),
    ]
    for state, order in product((State.RESTORING, State.RESTORE_FAILED), permutations(history)):
        assert conclude(state, order, to="undo", steps="a") is State.RESTORED


def test_a_step_that_is_gone_needs_no_second_answer() -> None:
    """The first undo failed for one of two steps, and a second one was asked for."""

    history = [*made("ab"), said("a", Proof.GONE, to="first undo", number=2)]
    assert conclude(State.RESTORING, history, to="undo", steps="ab") is None
    history.append(said("b", Proof.GONE, to="undo", number=2))
    assert conclude(State.RESTORING, history, to="undo", steps="ab") is State.RESTORED


def test_an_answer_to_the_first_undo_does_not_end_the_second() -> None:
    history = [*made("a"), said("a", Proof.STUCK, to="first undo", number=2)]
    assert conclude(State.RESTORING, history, to="undo", steps="a") is None
    history.append(said("a", Proof.STUCK, to="undo", number=3))
    assert conclude(State.RESTORING, history, to="undo", steps="a") is State.RESTORE_FAILED


# -- what turns up late -------------------------------------------------------


_SO_FAR = {
    State.RESTORING: made("a"),
    State.RESTORE_FAILED: [*made("a"), said("a", Proof.STUCK, to="undo", number=2)],
    State.RESTORED: [*made("a"), said("a", Proof.GONE, to="undo", number=2)],
    State.FAILED: [said("a", Proof.FAILED)],
}


@pytest.mark.parametrize("state", ENDED)
@pytest.mark.parametrize("late", [Proof.MADE, Proof.UNSURE])
def test_what_was_made_although_the_approval_had_ended_has_to_go(state: State, late: Proof) -> None:
    steps = "a" if state in (State.RESTORING, State.RESTORE_FAILED) else ""
    history = _SO_FAR[state]
    assert conclude(state, history, to="undo", steps=steps) in (None, state)
    history = [*history, said("b", late)]
    assert conclude(state, history, to="undo", steps=steps) is State.RESTORING


@pytest.mark.parametrize("state", sorted(set(State) - set(ENDED) - {State.APPLYING}))
def test_nothing_that_turns_up_moves_an_offer_that_is_accepted_or_kept(state: State) -> None:
    for proofs in product(Proof, repeat=2):
        history = [said(step, proof) for step, proof in zip("ab", proofs, strict=True)]
        assert conclude(state, history, to="grant", steps="ab") is None


def test_whatever_is_reported_every_conclusion_is_a_legal_move() -> None:
    chance = random.Random(5)
    for _ in range(20_000):
        history = [
            said(step, chance.choice(list(Proof)), to=to, number=chance.randint(1, 4))
            for step in "abc"
            for to in ("grant", "undo")
            if chance.random() < 0.5
        ]
        state = chance.choice(list(State))
        steps = "abc"[: chance.randint(0, 3)] if state in ENDED[:2] else ""
        if state is State.APPLYING:
            steps = "abc"
        to = "grant" if state is State.APPLYING else "undo"
        target = conclude(state, history, to=to, steps=steps)
        if target is not None and target is not state:
            check(state, target)


def test_after_an_undo_for_what_may_stand_nothing_is_left() -> None:
    """However an approval of three steps went, silence included."""

    for proofs in product((*DOING, None), repeat=3):
        history = [
            said(step, proof) for step, proof in zip("abc", proofs, strict=True) if proof
        ]
        back = may_stand(history, "abc")
        history += [said(step, Proof.GONE, to="undo", number=2) for step in back]
        assert not may_stand(history, "abc")
        if back:
            assert conclude(State.RESTORING, history, to="undo", steps=back) is State.RESTORED


# -- time ---------------------------------------------------------------------


def test_the_clock_that_leaves_less_is_believed() -> None:
    began = Moment(wall=1_000, mono=0)

    def left(wall: int, mono_ms: int, since: Moment | None = began) -> int:
        now = Moment(wall, mono_ms * 1_000_000)
        return time_left(ends=2_000, lasts=1_000, since=since, now=now)

    assert left(1_400, 400) == 600
    assert left(1_400, 900) == 100, "the wall clock was set back"
    assert left(1_900, 400) == 100, "the wall clock was set forward"
    assert left(2_000, 400) == 0 and left(1_100, 1_000) == 0
    assert left(500, 77, since=None) == 1_000, "never more than the whole"
    assert left(1_400, 77, since=None) == 600


def test_a_participant_remembers_longer_than_anybody_asks() -> None:
    """Even if the person asks in the last moment, and again and again after that."""

    assert LONGEST_WAIT_MS < LONGEST_STORY_MS
    assert 0 < LONGEST_UNDO_MS and LONGEST_UNDO_MS + LONGEST_STORY_MS <= LET_GO_AFTER_MS


@pytest.mark.parametrize("state", State)
def test_only_what_nobody_can_answer_any_more_is_forgotten(state: State) -> None:
    def gone(changed: int, *, at_most: int = 0) -> bool:
        return bool(forgettable([("it", state, changed, None)], keep_ms=50, at_most=at_most))

    closed, failed = state in CLOSED, state is State.RESTORE_FAILED
    assert gone(51) is gone(51, at_most=9) is (closed or failed), "it is old"
    assert gone(50) is closed, "there are too many"
    assert not gone(50, at_most=1)


def test_no_undo_outlives_the_longest_story() -> None:
    """Whoever tries again and again begins the week anew each time."""

    def gone(asked: int) -> bool:
        return bool(forgettable([("it", State.RESTORING, 0, asked)], keep_ms=50, at_most=9))

    assert not gone(LONGEST_STORY_MS)
    assert gone(LONGEST_STORY_MS + 1)


def test_old_offers_are_forgotten_and_of_too_many_the_oldest() -> None:
    def gone(closed: Iterable[tuple[str, int]]) -> set[str]:
        offers = [(name, State.KEPT, ago, None) for name, ago in closed]
        return set(forgettable(offers, keep_ms=50, at_most=2))

    assert gone([("a", 90), ("b", 50), ("c", 10)]) == {"a"}
    assert gone([("a", 40), ("b", 30), ("c", 20), ("d", 10)]) == {"a", "b"}
    assert gone([("b", 40), ("a", 40), ("c", 10)]) == {"a"}, "the name decides between equals"
    assert gone([]) == set()


# -- saying it again ----------------------------------------------------------


def test_an_undo_is_said_again_less_and_less_often() -> None:
    told: dict[str, Told] = {}
    said = []
    for second in range(3_600):
        if to_say(["undo"], [], told=told, now=second * 1_000):
            said.append(second)
            told["undo"] = told.get("undo", Told(0, 0)).again(second * 1_000)
    assert said[0] == 0
    assert [after - before for before, after in pairwise(said)] == [
        30, 60, 120, 240, 480, 600, 600, 600, 600,
    ]


def test_what_was_said_a_thousand_times_is_still_said() -> None:
    told = {"undo": Told(1_000, at=0)}
    assert to_say(["undo"], [], told=told, now=LONGEST_PAUSE_MS - 1) == set()
    assert to_say(["undo"], [], told=told, now=LONGEST_PAUSE_MS) == {"undo"}


@pytest.mark.parametrize("word", [None, *UNDOING])
def test_every_step_is_asked_for_until_there_is_an_answer(word: Proof | None) -> None:
    """After an answer that did not help only for two minutes, whatever becomes of the
    other steps. What somebody said about another command is no answer."""

    history = [*made("ab"), said("a", Proof.STUCK, to="another undo", number=2)]
    if word is not None:
        history.append(said("a", word, to="undo", number=3))
    just_now = still_asked("ab", history, to="undo", left=AFTER_AN_ANSWER_MS)
    later = still_asked("ab", history, to="undo", left=0)
    assert just_now == ({"b"} if word is Proof.GONE else {"a", "b"})
    assert later == ({"a", "b"} if word is None else {"b"})


def test_what_is_gone_is_not_asked_for_whoever_was_told_so() -> None:
    history = [*made("a"), said("a", Proof.GONE, to="another undo", number=2)]
    assert still_asked("a", history, to="undo", left=AFTER_AN_ANSWER_MS) == set()


def test_news_is_said_once() -> None:
    assert to_say([], ["kept"], told={}, now=5) == {"kept"}
    assert to_say([], ["kept"], told={"kept": Told(1, at=5)}, now=10**12) == set()
