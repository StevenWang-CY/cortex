"""Three clocks: the one on the wall, one that nobody sets, and one that counts sleep too."""

from __future__ import annotations

import sys
from uuid import UUID

import pytest

from cortex.application.clock import BoundedDeadline, Clock, FakeClock, SystemClock


def test_system_clock_satisfies_port_and_shares_boot_domain() -> None:
    first = SystemClock()
    second = SystemClock()
    assert isinstance(first, Clock)
    assert first.boot_id == second.boot_id
    assert first.unix_ms() > 0
    assert first.monotonic_ns() > 0


def test_fake_clock_separates_wall_jumps_from_elapsed_time() -> None:
    clock = FakeClock(wall_unix_ms=1_700_000_000_000, mono_ns=5_000)
    clock.advance(wall_ms=1_000, monotonic_ns=2_000)
    clock.jump_wall(-3_600_000)
    assert clock.monotonic_ns() == 7_000
    assert clock.unix_ms() == 1_699_996_401_000


def test_reboot_changes_domain_and_resets_only_monotonic_clock() -> None:
    clock = FakeClock(wall_unix_ms=123_000, mono_ns=99)
    old_boot = clock.boot_id
    clock.reboot()
    assert clock.boot_id != old_boot
    assert clock.unix_ms() == 123_000
    assert clock.monotonic_ns() == 0


def test_another_process_on_the_same_computer_finds_the_same_clock_that_counts_sleep() -> None:
    system = SystemClock()
    assert system.machine_boot == SystemClock().machine_boot
    if sys.platform in ("darwin", "linux"):
        assert UUID(system.machine_boot)
    clock = FakeClock(wall_unix_ms=123_000, mono_ns=99)
    process, computer = clock.boot_id, clock.machine_boot
    clock.restart()
    assert clock.boot_id != process
    assert (clock.machine_boot, clock.monotonic_ns()) == (computer, 99)
    clock.reboot()
    assert clock.machine_boot != computer


def test_invalid_fake_clock_movement_fails() -> None:
    with pytest.raises(ValueError):
        FakeClock(wall_unix_ms=-1)
    with pytest.raises(ValueError):
        FakeClock().advance(monotonic_ns=-1)
    with pytest.raises(ValueError):
        FakeClock().jump_wall(-1)


def test_continuous_time_counts_sleep_and_monotonic_time_does_not() -> None:
    clock = FakeClock(wall_unix_ms=1_000, mono_ns=5_000_000)
    clock.sleep(60_000)
    assert clock.monotonic_ns() == 5_000_000
    assert clock.continuous_ns() == 5_000_000 + 60_000 * 1_000_000
    assert clock.unix_ms() == 61_000


def test_system_continuous_clock_never_lags_the_monotonic_clock() -> None:
    clock = SystemClock()
    first = clock.continuous_ns()
    assert clock.continuous_ns() >= first
    if sys.platform == "darwin":
        # mach_continuous_time() is mach_absolute_time() plus every second the
        # machine has slept since boot, so it can only be ahead. By nothing, if it never slept.
        awake = clock.monotonic_ns()
        assert clock.continuous_ns() >= awake


# -- an end that nobody can put off ------------------------------------------


def test_an_end_does_not_move_with_the_clock_on_the_wall() -> None:
    clock = FakeClock(wall_unix_ms=1_000_000, mono_ns=9_000_000_000)
    deadline = BoundedDeadline.after(clock, 60_000)
    clock.advance(wall_ms=10_000, monotonic_ns=10_000_000_000)
    assert deadline.remaining_ms(clock) == 50_000
    clock.jump_wall(-900_000)
    assert deadline.remaining_ms(clock) == 50_000
    clock.advance(monotonic_ns=50_000_000_000)
    assert deadline.expired(clock)


def test_an_end_comes_early_if_the_clock_on_the_wall_is_set_past_it() -> None:
    clock = FakeClock(wall_unix_ms=1_000, mono_ns=0)
    deadline = BoundedDeadline.after(clock, 30_000)
    clock.jump_wall(31_000)
    assert deadline.remaining_ms(clock) == 0


def test_another_process_never_gives_more_than_the_whole_time() -> None:
    clock = FakeClock(wall_unix_ms=1_000_000, mono_ns=8_000_000_000)
    deadline = BoundedDeadline.after(clock, 120_000)
    clock.advance(wall_ms=30_000, monotonic_ns=30_000_000_000)
    clock.reboot(monotonic_ns=0)
    assert deadline.remaining_ms(clock) == 90_000
    clock.jump_wall(-1_000_000)
    assert deadline.remaining_ms(clock) == 120_000
