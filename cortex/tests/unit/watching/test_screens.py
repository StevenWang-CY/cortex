"""Where the screens are, learned from the moments in which a hand is at work."""

from __future__ import annotations

import random

import pytest

from cortex.services.watching.screens import ASKED, ENOUGH, KEPT, Screens

LAPTOP, DISPLAY, PHONE, WINDOW = (0.0, 0.62), (0.55, 0.45), (0.05, 1.15), (-1.1, 0.5)


class Head:
    """Turned to one thing after the other, and never quite still."""

    def __init__(self, seed: int = 1) -> None:
        self.dice = random.Random(seed)

    def to(self, thing: tuple[float, float], wide: float = 0.06) -> tuple[float, float]:
        return self.dice.gauss(thing[0], wide), self.dice.gauss(thing[1], wide)


def works(screens: Screens, head: Head, *things: tuple[float, float], times: int) -> None:
    for _ in range(times):
        screens.at_work(head.to(head.dice.choice(things)))


def how_often(screens: Screens, head: Head, thing: tuple[float, float], times: int = 400) -> float:
    """For what share of the glances there it says that this is none of the screens."""

    return sum(bool(screens.is_elsewhere(head.to(thing))) for _ in range(times)) / times


def test_nobody_says_anything_before_it_has_seen_them_at_work_for_twenty_minutes() -> None:
    screens, head = Screens(), Head()
    works(screens, head, LAPTOP, times=ENOUGH - 1)
    assert not screens.known and screens.is_elsewhere(WINDOW) is None
    works(screens, head, LAPTOP, times=1)
    assert screens.known and screens.is_elsewhere(WINDOW) is True


@pytest.mark.parametrize("seed", range(6))
def test_two_displays_are_found_as_well_as_one(seed: int) -> None:
    screens, head = Screens(), Head(seed)
    works(screens, head, LAPTOP, DISPLAY, times=400)
    assert how_often(screens, head, LAPTOP) < 0.02 and how_often(screens, head, DISPLAY) < 0.02
    assert how_often(screens, head, PHONE) > 0.95 and how_often(screens, head, WINDOW) > 0.99


@pytest.mark.parametrize("seed", range(6))
def test_what_lies_between_two_displays_and_is_never_looked_at_is_no_screen(seed: int) -> None:
    screens, head = Screens(), Head(seed)
    works(screens, head, (-1.0, 0.5), (1.0, 0.5), times=400)
    assert how_often(screens, head, (0.0, 0.5)) > 0.95


@pytest.mark.parametrize("seed", range(6))
def test_a_display_that_is_seldom_used_is_one(seed: int) -> None:
    screens, head = Screens(), Head(seed)
    works(screens, head, *[LAPTOP] * 9, DISPLAY, times=KEPT)
    assert how_often(screens, head, DISPLAY) < 0.05


@pytest.mark.parametrize("seed", range(6))
def test_a_phone_they_look_at_now_and_then_with_a_hand_on_the_mouse_is_no_screen(seed: int) -> None:
    screens, head = Screens(), Head(seed)
    works(screens, head, *[LAPTOP] * 99, PHONE, times=KEPT)
    assert how_often(screens, head, PHONE) > 0.8


def test_another_desk_is_learned_within_minutes() -> None:
    """Of forty moments with a hand at work eight were "elsewhere", so it begins anew."""

    screens, head = Screens(), Head()
    works(screens, head, LAPTOP, times=KEPT)
    there = (0.7, 0.2)
    assert screens.is_elsewhere(there)
    after = 0
    while screens.is_elsewhere(there):
        screens.at_work(head.to(there))
        after += 1
    assert after <= ASKED, "nothing is said any more, and that is no mistake"
    works(screens, head, there, times=ENOUGH)
    assert screens.known and how_often(screens, head, there) < 0.02
    works(screens, head, there, times=KEPT)
    assert how_often(screens, head, LAPTOP) > 0.95, "an hour later nobody sits there any more"


def test_what_was_an_hour_of_work_ago_does_not_count_any_more() -> None:
    screens, head = Screens(), Head()
    works(screens, head, LAPTOP, DISPLAY, times=200)
    works(screens, head, LAPTOP, times=KEPT)
    assert how_often(screens, head, DISPLAY) > 0.95
    assert sum(screens._cells.values()) == KEPT


def test_nothing_is_left_of_what_was_forgotten() -> None:
    screens, head = Screens(), Head()
    works(screens, head, LAPTOP, times=100)
    screens.forget()
    assert not screens.known and screens.is_elsewhere(PHONE) is None and not screens._cells
