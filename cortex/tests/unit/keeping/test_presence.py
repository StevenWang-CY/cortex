"""Since when nobody has touched this Mac, also when it slept in between."""

from __future__ import annotations

import pytest

from cortex.application.clock import FakeClock
from cortex.services.keeping.presence import Presence
from cortex.tests.support.played import CHROME, SECOND, PlayedMac

HOURS = 3_600_000


@pytest.fixture
def mac() -> PlayedMac:
    return PlayedMac(FakeClock(wall_unix_ms=1_900_000_000_000, mono_ns=50 * SECOND))


def test_it_is_the_time_since_the_last_touch(mac: PlayedMac) -> None:
    presence = Presence(mac.clock, mac)
    mac.wait(40)
    assert presence.idle() == pytest.approx(40)
    mac.is_bumped()
    mac.wait(3)
    assert presence.idle() == pytest.approx(3)


def test_nobody_can_be_there_while_the_display_sleeps_or_the_screen_is_locked(
    mac: PlayedMac,
) -> None:
    presence = Presence(mac.clock, mac)
    mac.locked = True
    assert (presence.idle(), presence.since_hands()) == (None, None)
    mac.locked = False
    assert (presence.idle(), presence.since_hands()) == (0, 0)


def test_nobody_is_there_if_the_system_cannot_tell(mac: PlayedMac) -> None:
    presence = Presence(mac.clock, mac)
    mac.tells = False
    assert (presence.idle(), presence.since_hands()) == (None, None)


def test_a_mac_that_wakes_by_itself_was_not_touched(mac: PlayedMac) -> None:
    presence = Presence(mac.clock, mac)
    mac.wait(20)
    mac.clock.sleep(3 * HOURS)
    assert presence.idle() == pytest.approx(3 * 3600 + 20)
    mac.wait(10)
    assert presence.idle() == pytest.approx(3 * 3600 + 30)


def test_a_sleep_counts_only_until_the_next_touch(mac: PlayedMac) -> None:
    presence = Presence(mac.clock, mac)
    mac.wait(1)
    mac.clock.sleep(600_000)
    assert presence.idle() == pytest.approx(601)
    mac.wait(5)
    mac.is_bumped()
    mac.wait(2)
    assert presence.idle() == pytest.approx(2)


def test_only_the_sleeps_since_the_last_touch_count(mac: PlayedMac) -> None:
    presence = Presence(mac.clock, mac)
    mac.clock.sleep(600_000)
    presence.idle()
    mac.wait(5)
    mac.is_bumped()
    mac.wait(5)
    mac.clock.sleep(60_000)
    presence.idle()
    mac.wait(5)
    mac.clock.sleep(30_000)
    assert presence.idle() == pytest.approx(5 + 60 + 5 + 30)


def test_what_was_slept_before_cortex_began_is_not_held_against_anybody(mac: PlayedMac) -> None:
    mac.clock.sleep(8 * HOURS)
    mac.wait(1)
    mac.is_bumped()
    presence = Presence(mac.clock, mac)
    mac.wait(4)
    assert presence.idle() == pytest.approx(4)


# -- hands ------------------------------------------------------------------


def test_a_pointer_that_moves_is_no_hand_at_work(mac: PlayedMac) -> None:
    presence = Presence(mac.clock, mac)
    mac.is_typed_on()
    mac.wait(10)
    mac.is_bumped()
    mac.wait(1)
    assert presence.idle() == pytest.approx(1)
    assert presence.since_hands() == pytest.approx(11)


def test_whoever_typed_right_before_the_lid_was_closed_is_not_typing_when_it_opens(
    mac: PlayedMac,
) -> None:
    presence = Presence(mac.clock, mac)
    mac.is_typed_on()
    mac.wait(1)
    mac.clock.sleep(8 * HOURS)
    assert presence.since_hands() == pytest.approx(8 * 3600 + 1)


def test_what_is_in_front_is_asked_each_time(mac: PlayedMac) -> None:
    presence = Presence(mac.clock, mac)
    before = presence.in_front()
    mac.front = CHROME
    assert (before, presence.in_front()) == ("com.microsoft.VSCode", CHROME)
