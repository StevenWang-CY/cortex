"""The breath as something to hear, for those who close their eyes."""

from __future__ import annotations

import io
import wave
from typing import Final

import numpy as np
from numpy.typing import NDArray
from PySide6.QtCore import QTimer

from cortex.apps.desktop_shell.views.breathing.model import BREATH, IN, OUT

RATE: Final = 22_050
_LOUD: Final = 0.35
"""Of what the Mac is set to."""
_FADE_S: Final = 0.2
"""A sound that breaks off is louder than any other."""

Samples = NDArray[np.float64]


def one_breath() -> Samples:
    """A low tone that swells and fades as the line rises and falls, and a soft bell at each
    turn: a higher one to breathe in, a lower one to breathe out.

    From -1 to 1. It ends as it begins, so it can be played over and over.
    """

    at = np.arange(round(BREATH * RATE)) / RATE
    rising = (1 - np.cos(np.pi * at / IN)) / 2
    falling = (1 + np.cos(np.pi * (at - IN) / OUT)) / 2
    level = np.where(at < IN, rising, falling)
    # Whole numbers of waves, or there would be a click where it begins anew.
    tone = np.sin(2 * np.pi * 110 * at) + 0.5 * np.sin(2 * np.pi * 165 * at)
    breath: Samples = 0.16 * (0.15 + 0.85 * level) * tone + _bell(at, 330) + _bell(at - IN, 220)
    return breath


def _bell(at: Samples, pitch: float) -> Samples:
    """It is struck at the moment 0."""

    after = np.maximum(at, 0)
    struck = 0.22 * np.minimum(after / 0.012, 1) * np.exp(-after / 0.8)
    bell: Samples = struck * (np.sin(2 * np.pi * pitch * after) + 0.3 * np.sin(4 * np.pi * pitch * after))
    return bell


def as_file(samples: Samples) -> bytes:
    """What a player takes for a file."""

    kept = io.BytesIO()
    with wave.open(kept, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes((samples * 32_767).astype("<i2").tobytes())
    return kept.getvalue()


class BreathSound:
    """Plays one breath after the other until it is told to stop.

    The Mac has a player of its own. The one that comes with Qt brings half a video studio
    with it, and takes seconds to load.
    """

    def __init__(self) -> None:
        """Raises ``ImportError`` where there is no such player, and ``OSError`` if it cannot
        play."""

        import AVFoundation
        import Foundation

        breath = as_file(one_breath())
        self.player, why = AVFoundation.AVAudioPlayer.alloc().initWithData_fileTypeHint_error_(
            Foundation.NSData.dataWithBytes_length_(breath, len(breath)), "com.microsoft.waveform-audio", None
        )
        if self.player is None:
            raise OSError(str(why))
        self.player.setNumberOfLoops_(-1)
        self.player.setVolume_(_LOUD)

    def play_from(self, seconds: float) -> None:
        """Where the line is so long after the first breath. By itself, the player goes on after a
        sleep of the Mac where it was before."""

        self.player.setCurrentTime_(seconds % BREATH)
        self.player.play()

    def stop(self) -> None:
        self.player.setVolume_fadeDuration_(0.0, _FADE_S)
        QTimer.singleShot(round(_FADE_S * 1000) + 50, self.player.stop)
