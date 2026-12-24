"""What versions up to 0.6 had spent, so that an update does not fill up the limit of the day.

Since then :mod:`cortex.link.service` keeps account of it, for one Mac as for several.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from cortex.libs.ports.spending import MICROS

logger = logging.getLogger(__name__)

FILE = "cost_ledger.json"
"""In the folder for settings."""


def spent_before_the_update(ledger: Path, now: int) -> int:
    """What was written down there for today, in millionths of a dollar."""

    try:
        days = json.loads(ledger.read_text(encoding="utf-8"))
        days = days.get("days", days)
        today = datetime.fromtimestamp(now / 1000).date().isoformat()
        return round(float(days.get(today, {}).get("total_usd", 0.0)) * MICROS)
    except FileNotFoundError:
        return 0
    except (OSError, ValueError, AttributeError, TypeError) as error:
        logger.warning("What was spent before the update cannot be read: %s", error)
        return 0


__all__ = ["FILE", "spent_before_the_update"]
