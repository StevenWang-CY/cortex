"""One part that fails takes no other with it. No Qt.

Somebody relies on Cortex to take things back. It may lose a picture, but never the way to that.
So whoever tells something to several parts, or builds or ends several windows, does each of
them for itself, through :func:`apart`.

A mistake is written down once for each part and place, because a window may hear the same thing
every minute. It is counted every time. At its end the app says whether there was any, and a
release in which there was one is not let out.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Final, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")

NONE_AT_ALL: Final = "The app has ended, and nothing in it has gone wrong"
"""Its last words. The check of a release looks for them."""

_written: Final[set[tuple[str, str, str, int]]] = set()
_counted: Final[list[int]] = [0]


def apart(part: Callable[..., T], *what: Any, **named: Any) -> T | None:
    """Call it. If it fails, that is written down, and whoever has called it goes on."""

    try:
        return part(*what, **named)
    except Exception as error:
        note(_name_of(part), error)
        return None


def note(where: str, error: BaseException) -> None:
    """Something has gone wrong there."""

    _counted[0] += 1
    mistake = (where, type(error).__name__, *_place_of(error))
    if mistake not in _written:
        _written.add(mistake)
        logger.critical("Something went wrong in %s", where, exc_info=_without_words(error))


def how_many() -> int:
    """In this program, up to now."""

    return _counted[0]


def _name_of(part: object) -> str:
    """"DaysPage.apply_day". What has no name of its own has that of what it was made from."""

    made_from = getattr(part, "func", part)
    return str(getattr(made_from, "__qualname__", type(made_from).__name__))


def _place_of(error: BaseException) -> tuple[str, int]:
    """The line it comes from."""

    trace = error.__traceback__
    while trace is not None and trace.tb_next is not None:
        trace = trace.tb_next
    return ("", 0) if trace is None else (trace.tb_frame.f_code.co_filename, trace.tb_lineno)


def _without_words(error: BaseException) -> BaseException:
    """A document that makes no sense says what stands in it, and that may be a goal or a page.
    Then only the number of its mistakes is for the log."""

    count = getattr(error, "error_count", None)
    if not callable(count):
        return error
    said = ValueError(f"{type(error).__name__} with {count()} mistakes")
    return said.with_traceback(error.__traceback__)


__all__ = ["NONE_AT_ALL", "apart", "how_many", "note"]
