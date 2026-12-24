"""Which stops somebody has been through on the first day, over a restart too.

Both files are those that versions up to 0.6 wrote. Whoever has been to the end with one of
them knows what Cortex does, has been asked about Claude and about browser and editor, and is not
asked again. But they have not heard yet what is new, so for them it goes on at that, once. What
they had and this has not, such as a step for the camera, stays in the file untouched.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Final

from cortex.libs.config.settings import get_config
from cortex.libs.utils.atomic_write import atomic_write_json
from cortex.libs.utils.platform import get_config_dir

logger = logging.getLogger(__name__)

STOPS: Final = (
    ("what_it_does", "What it does"),
    ("focus_and_strain", "Focus and strain"),
    ("extensions", "Browser and editor"),
    ("llm_backend", "Claude"),
    ("another_mac", "Another Mac"),
)
"""What each is called in the file, and on the line. What nothing works without comes first, and what
some do without comes after it."""

_GENERATION: Final = 2
"""Of these stops. It goes up when there is something new that everybody has to hear of."""
_KNOWN_BEFORE: Final = frozenset({"what_it_does", "llm_backend", "extensions"})
"""What is behind whoever has been to the end of the first generation, written down or not."""


def progress_path() -> Path:
    return get_config_dir() / "onboarding_state.json"


def finished_path() -> Path:
    """It is there once somebody has been to the end, and says of which generation."""

    return Path(get_config().storage.path) / ".onboarding_complete"


class Progress:
    """The stops that are behind somebody. Any of them can be passed, and gone back to."""

    def __init__(self, path: Path | None = None, finished: Path | None = None) -> None:
        self._path = path or progress_path()
        self._finished = finished or finished_path()
        self._done = _read(self._path)
        self.from_before = 0 < _generation(self._finished) < _GENERATION
        """They know Cortex from an older version, and only something of this is new to them."""
        if self.from_before:
            self._done |= _KNOWN_BEFORE

    @property
    def done(self) -> tuple[int, ...]:
        """Their places on the line."""

        return tuple(place for place, (name, _) in enumerate(STOPS) if name in self._done)

    def next_after(self, place: int = -1) -> int | None:
        """The next stop that nobody has been at, or ``None`` if there is none any more."""

        return next((one for one in range(place + 1, len(STOPS)) if one not in self.done), None)

    def leave(self, place: int) -> None:
        """Somebody has answered this one, or has gone on without."""

        name = STOPS[place][0]
        if name not in self._done:
            self._done.add(name)
            self._write()

    def open_again(self, place: int) -> None:
        """What was answered there does not hold any more. That is not written down: it is asked in
        this window, and in no other."""

        self._done.discard(STOPS[place][0])

    @property
    def is_over(self) -> bool:
        return _generation(self._finished) >= _GENERATION

    def finish(self) -> None:
        """The first day is over, whatever was left out of it."""

        try:
            self._finished.parent.mkdir(parents=True, exist_ok=True)
            self._finished.write_text(f"completed {_GENERATION}\n", encoding="utf-8")
        except OSError as error:
            logger.warning("That the first day is over could not be written down: %s", error)

    def _write(self) -> None:
        try:
            atomic_write_json(self._path, {"completed_steps": sorted(self._done), "version": 1})
        except OSError as error:
            # It is asked again next time. That is no reason to stop somebody now.
            logger.warning("How far somebody has come could not be written down: %s", error)


def _generation(finished: Path) -> int:
    """0 if nobody has been to the end. The first one wrote only "completed"."""

    try:
        words = finished.read_text(encoding="utf-8").split()
    except FileNotFoundError:
        return 0
    except (OSError, ValueError):
        return 1
    return int(words[-1]) if words and words[-1].isdecimal() else 1


def _read(path: Path) -> set[str]:
    try:
        kept = json.loads(path.read_text(encoding="utf-8"))
        return {str(name) for name in kept["completed_steps"]}
    except FileNotFoundError:
        return set()
    except (OSError, ValueError, KeyError, TypeError) as error:
        logger.warning("How far somebody had come cannot be read: %s", error)
        return set()


__all__ = ["STOPS", "Progress", "finished_path", "progress_path"]
