"""Where Qt calls us: to draw, to measure, and to say what a hand has done.

An error that leaves such a function goes into Qt, and there it can end the whole program, with the
daemon in it. So it stays here. It goes where every error in a window goes, once for each place it
comes from, and Qt gets an answer that does no harm: nothing is drawn, nothing has a size, and a
key was not wanted.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Mapping
from functools import wraps
from typing import Any, Final, TypeVar, cast

from PySide6.QtCore import QSize, Qt

F = TypeVar("F", bound=Callable[..., Any])

_HARMLESS: Final[Mapping[str, Callable[[], Any]]] = {
    "None": lambda: None,
    "bool": bool,
    "int": int,
    "QSize": QSize,
    "QLayoutItem | None": lambda: None,
    "Qt.Orientation": lambda: Qt.Orientation(0),
}
"""An answer for each thing that Qt may want to have."""

_TOLD: Final[set[tuple[str, int]]] = set()
"""Places that have told of an error. A window is drawn many times in a second."""


def called_by_qt(override: F) -> F:
    """For every function of Qt that a class of ours has a version of."""

    harmless = _HARMLESS[override.__annotations__["return"]]

    @wraps(override)
    def answer(*args: Any, **kwargs: Any) -> Any:
        try:
            return override(*args, **kwargs)
        except Exception as error:
            _tell(error)
            return harmless()

    answer.__dict__["is_called_by_qt"] = True
    return cast(F, answer)


def _tell(error: Exception) -> None:
    trace = error.__traceback__
    while trace is not None and trace.tb_next is not None:
        trace = trace.tb_next
    place = (trace.tb_frame.f_code.co_filename, trace.tb_lineno) if trace is not None else ("", 0)
    if place not in _TOLD:
        _TOLD.add(place)
        sys.excepthook(type(error), error, error.__traceback__)


__all__ = ["called_by_qt"]
