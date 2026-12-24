"""The rhythm of the breathing screen, its words and its sound."""

from __future__ import annotations

import io
import subprocess
import sys
import wave
from itertools import pairwise

import numpy as np
import pytest

from cortex.apps.desktop_shell.views.breathing.awake import display_on
from cortex.apps.desktop_shell.views.breathing.model import (
    ABOUT,
    BREATHS,
    IN,
    LASTS,
    OUT,
    about_the_pulse,
    left,
    step,
    where,
)
from cortex.apps.desktop_shell.views.breathing.sound import (
    RATE,
    BreathSound,
    Samples,
    as_file,
    one_breath,
)
from cortex.services.presentation.words import number
from cortex.tests.support.desktop import application, until


def test_it_needs_no_qt() -> None:
    script = (
        "import sys, cortex.apps.desktop_shell.views.breathing.model;"
        "assert not [name for name in sys.modules if name.startswith('PySide6')]"
    )
    subprocess.run([sys.executable, "-c", script], check=True, timeout=30)


def test_five_minutes_are_five_minutes() -> None:
    """And whole breaths: nobody is sent back to work with full lungs."""

    assert LASTS == 300 == BREATHS * (IN + OUT)
    assert ABOUT == f"In for {number(int(IN))} seconds, out for {number(int(OUT))}."


def test_what_is_left_is_said_in_words_once_a_minute() -> None:
    """Whoever sees the seconds run counts them."""

    said = {second / 10: left(second / 10) for second in range(-20, 3_001)}
    changes = {second: words for second, words in said.items() if words != said.get(round(second - 0.1, 1))}
    assert changes == {
        -2.0: "About five minutes left.", 60.0: "About four minutes left.", 120.0: "About three minutes left.",
        180.0: "About two minutes left.", 240.0: "Less than a minute left.",
    }


def test_it_rises_for_four_seconds_and_falls_for_six() -> None:
    for breath in (0, 10, 290):
        ways = [where(breath + at) for at in (0, 2, 3.999, 4, 7, 9.999)]
        assert [place.way for place in ways] == [0, 0, 0, 1, 1, 1]
        assert [round(place.x, 2) for place in ways] == [0, 0.2, 0.4, 0.4, 0.7, 1]
        assert [round(place.y, 2) for place in ways] == [0, 0.5, 1, 1, 0.5, 0]


def test_nothing_about_the_line_is_sudden() -> None:
    """Not at the turns either, and not from one breath to the next."""

    heights = [where(at / 100).y for at in range(2_001)]
    ways = [after - before for before, after in pairwise(heights)]
    assert max(map(abs, ways)) < 0.004
    assert max(abs(after - before) for before, after in pairwise(ways)) < 0.0001


def test_no_eye_has_to_jump_with_the_dot_from_one_edge_to_the_other() -> None:
    """It goes out before that, and comes in after it. Before the first breath it is there."""

    seen = {at: round(where(at).seen, 2) for at in (0, 0.1, 5, 9.7, 9.85, 10, 10.15, 10.3)}
    assert seen == {0: 1, 0.1: 1, 5: 1, 9.7: 1, 9.85: 0.5, 10: 0, 10.15: 0.5, 10.3: 1}
    assert {where(step(second)).seen for second in range(300)} == {1}, "with less motion nothing goes out"


def test_with_less_motion_there_is_one_step_a_second() -> None:
    """Each shows the middle of its second: four on the way up, six on the way down."""

    assert [step(at) for at in (0, 0.99, 1, 3.5, 299.9)] == [0.5, 0.5, 1.5, 3.5, 299.5]
    places = [where(step(second)) for second in range(10)]
    assert [place.way for place in places] == [0] * 4 + [1] * 6
    assert [round(place.x, 2) for place in places] == [0.05, 0.15, 0.25, 0.35, 0.45, 0.55, 0.65, 0.75, 0.85, 0.95]


@pytest.mark.parametrize(
    ("before", "after", "said"),
    [
        (76.2, 69.8, "Your pulse went from 76 to 70 a minute."),
        (66.0, 71.0, "Your pulse went from 66 to 71 a minute."),
        (71.51, 71.49, "Your pulse stayed at about 72 a minute."),
        (72.4, 67.5, "Your pulse stayed at about 70 a minute."),
        (None, 70.0, ""), (76.0, None, ""), (None, None, ""),
    ],
)
def test_the_pulse_is_told_without_a_judgement(before: float | None, after: float | None, said: str) -> None:
    """And less than five beats are no change: the camera reads no better than that (ADR 0015)."""

    assert about_the_pulse(before, after) == said


# -- the sound --------------------------------------------------------------


def loudness(samples: Samples, begin: float, end: float) -> float:
    return float(np.sqrt((samples[int(begin * RATE) : int(end * RATE)] ** 2).mean()))


def pitch(samples: Samples, begin: float) -> float:
    piece = samples[int(begin * RATE) : int((begin + 0.4) * RATE)]
    heard = np.abs(np.fft.rfft(piece * np.hanning(len(piece))))
    return float(np.fft.rfftfreq(len(piece), 1 / RATE)[heard.argmax()])


def test_the_sound_lasts_as_long_as_the_breath_and_can_go_round() -> None:
    breath = one_breath()
    assert len(breath) == (IN + OUT) * RATE
    assert abs(breath).max() < 0.5, "soft"
    inside = abs(np.diff(breath)).max()
    assert abs(breath[0] - breath[-1]) <= inside, "it would click where it begins anew"


def test_with_closed_eyes_one_hears_which_way_it_goes() -> None:
    breath = one_breath()
    assert pitch(breath, 0.02) > pitch(breath, IN + 0.02) + 50, "a higher bell to breathe in"
    rising = [loudness(breath, at, at + 0.5) for at in (2, 2.5, 3, 3.5)]
    falling = [loudness(breath, at, at + 0.5) for at in (6.5, 7.5, 8.5, 9.5)]
    assert rising == sorted(rising) and falling == sorted(falling, reverse=True)
    assert max(falling) < max(rising)


def test_a_player_can_read_it() -> None:
    with wave.open(io.BytesIO(as_file(one_breath()))) as file:
        assert (file.getnchannels(), file.getsampwidth(), file.getframerate()) == (1, 2, RATE)
        assert file.getnframes() == 10 * RATE


def test_the_mac_is_told_to_play_it_over_and_over() -> None:
    """It is loaded here and never played. A third of what the Mac is set to is enough."""

    pytest.importorskip("AVFoundation")
    player = BreathSound().player
    assert player.duration() == 10 and player.numberOfLoops() == -1
    assert player.volume() == pytest.approx(0.35) and not player.isPlaying()


class Player:
    """Writes down what it is told, in place of the one of macOS."""

    def __init__(self) -> None:
        self.told: list[object] = []

    def setCurrentTime_(self, seconds: float) -> None:  # noqa: N802
        self.told.append(seconds)

    def play(self) -> None:
        self.told.append("play")

    def setVolume_fadeDuration_(self, volume: float, seconds: float) -> None:  # noqa: N802
        self.told.append((volume, seconds > 0))

    def stop(self) -> None:
        self.told.append("stop")


@pytest.fixture
def played() -> tuple[BreathSound, Player]:
    pytest.importorskip("AVFoundation")
    application()
    sound, player = BreathSound(), Player()
    sound.player = player
    return sound, player


def test_it_begins_anywhere_in_a_breath(played: tuple[BreathSound, Player]) -> None:
    sound, player = played
    sound.play_from(0.0)
    sound.play_from(27.5)
    assert player.told == [0.0, "play", 7.5, "play"]


def test_it_fades_before_it_stops(played: tuple[BreathSound, Player]) -> None:
    sound, player = played
    sound.stop()
    assert player.told == [(0.0, True)]
    until(lambda: player.told[-1] == "stop")


# -- the display ------------------------------------------------------------


class Process:
    """Writes down what the system is asked for."""

    def __init__(self) -> None:
        self.kept: list[str] = []
        self.how = 0

    def beginActivityWithOptions_reason_(self, how: int, why: str) -> str:  # noqa: N802
        self.how = how
        self.kept.append(why)
        return why

    def endActivity_(self, kept: str) -> None:  # noqa: N802
        self.kept.remove(kept)


@pytest.fixture
def process(monkeypatch: pytest.MonkeyPatch) -> Process:
    process = Process()

    class Foundation:
        NSActivityUserInitiated, NSActivityIdleDisplaySleepDisabled = 1, 2

        class NSProcessInfo:
            processInfo = staticmethod(lambda: process)

    monkeypatch.setitem(sys.modules, "Foundation", Foundation)
    return process


def test_the_display_stays_on_and_only_as_long_as_it_has_to(process: Process) -> None:
    with display_on("Breathing"):
        assert process.kept == ["Breathing"] and process.how == 3
    assert process.kept == []
    with pytest.raises(ZeroDivisionError), display_on("Breathing"):
        _ = 1 / 0
    assert process.kept == []


def test_elsewhere_it_goes_on_without(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "Foundation", None)
    with display_on("Breathing"):
        pass
