"""When the camera may be opened, and what a person is told when it may not."""

from __future__ import annotations

import itertools
from dataclasses import fields

import pytest

from cortex.services.camera.allowed import Permission, why_not
from cortex.tests.unit.camera.double import FakeFacts


def test_nothing_speaks_against_it() -> None:
    for asked_for, is_open in itertools.product((True, False), repeat=2):
        assert why_not(FakeFacts(), asked_for=asked_for, is_open=is_open) is None


@pytest.mark.parametrize(
    ("fact", "why"),
    [
        ("is_paused", "Cortex is paused."),
        ("is_locked", "The screen is locked."),
        ("is_closed", "The lid is closed."),
        ("calling", "You are on a call."),
        ("warm", "This Mac is too warm."),
    ],
)
def test_what_is_never_allowed(fact: str, why: str) -> None:
    """Whoever has asked for it, and also when it is open already."""

    for asked_for, is_open in itertools.product((True, False), repeat=2):
        assert why_not(FakeFacts(**{fact: True}), asked_for=asked_for, is_open=is_open) == why


def test_somebody_elses_camera_is_left_alone_and_our_own_is_no_reason() -> None:
    facts = FakeFacts(used=True)
    assert why_not(facts, asked_for=True) == "Another program is using the camera."
    assert why_not(facts, asked_for=True, is_open=True) is None


@pytest.mark.parametrize(
    ("said", "asked_for", "why"),
    [
        ("granted", False, None),
        ("refused", True, "macOS doesn’t let Cortex use the camera."),
        ("refused", False, "macOS doesn’t let Cortex use the camera."),
        ("not asked", False, "You haven’t allowed Cortex to use the camera."),
        ("not asked", True, None),
    ],
)
def test_macos_asks_the_person_only_when_they_have_just_pressed_something(
    said: Permission, asked_for: bool, why: str | None
) -> None:
    assert why_not(FakeFacts(said=said), asked_for=asked_for) == why


@pytest.mark.parametrize(
    ("left", "asked_for", "why"),
    [
        (None, False, None),
        (0.09, True, "The battery is nearly empty."),
        (0.09, False, "The battery is nearly empty."),
        (0.11, True, None),
        (0.11, False, "The battery is low."),
        (0.29, False, "The battery is low."),
        (0.31, False, None),
    ],
)
def test_the_battery_counts_more_when_nobody_has_asked(
    left: float | None, asked_for: bool, why: str | None
) -> None:
    assert why_not(FakeFacts(left=left), asked_for=asked_for) == why


def test_low_power_mode_is_a_reason_only_when_nobody_has_asked() -> None:
    assert why_not(FakeFacts(saving=True), asked_for=True) is None
    assert why_not(FakeFacts(saving=True), asked_for=False) == "Low Power Mode is on."


def test_every_reason_is_a_sentence_for_a_person() -> None:
    """The breathing screen says "The camera is closed." before it."""

    values = {"left": (0.05, 0.2), "said": ("refused", "not asked")}
    said = {
        why_not(FakeFacts(**{field.name: value}), asked_for=asked_for)
        for field in fields(FakeFacts)
        for value in values.get(field.name, (True,))
        for asked_for in (True, False)
    }
    reasons = [reason for reason in said if reason is not None]
    assert len(reasons) == 11
    for reason in reasons:
        assert reason[0].isupper() or reason.startswith("macOS")
        assert reason.endswith(".") and reason.count(".") == 1


def test_a_fact_that_nobody_can_tell_speaks_against_it() -> None:
    class Broken(FakeFacts):
        def battery(self) -> float | None:
            raise OSError("no such service: AppleSmartBattery")

    said = why_not(Broken(), asked_for=True)
    assert said == "Cortex can’t tell whether it may use the camera."


def test_what_costs_time_is_not_asked_every_second() -> None:
    """While it is open, macOS itself takes away a permission, and the camera is our own."""

    class Counting(FakeFacts):
        def in_use(self) -> bool:
            raise AssertionError

        def permission(self) -> Permission:
            raise AssertionError

    assert why_not(Counting(), asked_for=True, is_open=True) is None
