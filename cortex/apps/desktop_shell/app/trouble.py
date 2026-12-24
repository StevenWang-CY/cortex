"""Why Cortex is not there, in words for whoever sits here. No Qt.

What an error says itself is for the log: it may name files, and it was not written for them.
"""

from __future__ import annotations

from typing import Final

from cortex.libs.utils.daemon_process import PortTaken
from cortex.storage.database import (
    StorageBusyError,
    StorageCapacityError,
    StorageCorruptionError,
    StorageNewerError,
    StorageReadOnlyError,
)


class Ended(RuntimeError):
    """It has ended in order, and nobody here asked it to."""


_DID_NOT_START: Final = "Cortex didn’t start."
_LOG: Final = "Its log says what happened."
_BECAUSE: Final[tuple[tuple[type[BaseException], str], ...]] = (
    (StorageNewerError, "A newer Cortex was here before. This one can’t read what it has kept."),
    (StorageCapacityError, "The disk is full. Make some room, then try again."),
    (StorageReadOnlyError, "It may not write in its folder, so it could keep nothing."),
    (StorageBusyError, "Another program has its database open."),
    (StorageCorruptionError, "Its database can’t be read. Nothing was changed in it."),
)
"""The first that fits."""


def why(error: BaseException, *, had_begun: bool = False) -> tuple[str, str]:
    """A title, and a line below it."""

    if had_begun or isinstance(error, Ended):
        return "Cortex has stopped.", f"Nobody asked it to. {_LOG}"
    if isinstance(error, PortTaken):
        if error.cortex:
            return "Cortex runs already.", "It has no window. Quit it first, then start this one."
        return _DID_NOT_START, f"Another program uses port {error.port}, which it needs."
    return _DID_NOT_START, next((text for kind, text in _BECAUSE if isinstance(error, kind)), _LOG)


__all__ = ["Ended", "why"]
