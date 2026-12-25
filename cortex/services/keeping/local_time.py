"""How this Mac writes hours, and in which time zone it is."""

from __future__ import annotations

import os
import re
import sys
from datetime import datetime, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cortex.services.presentation.words import Calendar

_WHERE = "/etc/localtime"
"""A link to the file of the zone. The system moves it when somebody travels."""


def this_mac() -> Calendar:
    """Ask the system. It is asked each time, because people travel and change their mind."""

    return Calendar(_zone(), _hours24())


def _zone() -> tzinfo:
    """Whoever has set ``TZ`` for a program means it, and every other program goes by that."""

    if name := os.environ.get("TZ") or os.path.realpath(_WHERE).partition("/zoneinfo/")[2]:
        try:
            return ZoneInfo(name)
        except (OSError, ValueError, ZoneInfoNotFoundError):
            pass
    # Good for now, but it does not know when the clocks change.
    zone = datetime.now().astimezone().tzinfo
    assert zone is not None
    return zone


def _hours24() -> bool:
    """Whether it is 14:02 or 2:02 pm. In the pattern for an hour, "h" counts to twelve."""

    if sys.platform != "darwin":
        return True
    try:
        from Foundation import NSDateFormatter, NSLocale
    except ImportError:
        return True
    pattern = NSDateFormatter.dateFormatFromTemplate_options_locale_(
        "j", 0, NSLocale.autoupdatingCurrentLocale()
    )
    return not re.search("[hK]", re.sub("'[^']*'", "", pattern or ""))


__all__ = ["this_mac"]
