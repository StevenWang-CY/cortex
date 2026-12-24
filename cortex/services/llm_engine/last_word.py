"""What came of the last request, and what follows from it for the next one.

Most trouble is over a little later. Some is not: a key that is refused today is refused tomorrow, too,
until somebody does something about it. All that would go until then would go to be turned away. So
after such an answer nothing goes any more that nobody has read, until there is reason to think that it
would be taken.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final

WORKS: Final = "works"
STAYS: Final = frozenset(
    {
        "auth_error", "workspace_missing", "model_unavailable", "retention_too_short", "bad_request",
        "account_limit",
    }
)  # fmt: skip
"""It is the same the next time, unless somebody does something about it."""
A_QUESTION_SHOWS: Final = frozenset({"auth_error", "workspace_missing", "model_unavailable"})
"""Whether that is still so, if whoever is asked has a question that costs nothing."""
AN_HOUR: Final = 3_600.0
"""Seconds until one more goes to find out, where no question shows it."""
_SAYS_NOTHING: Final = frozenset(
    {"no_connection", "no_answer", "busy", "server_error", "out_of_time", "failed"}
)
"""Whether a key is taken, nobody has heard in that case. So it does not end a refusal."""


@dataclass(frozen=True, slots=True)
class LastWord:
    came: str = ""
    """:data:`WORKS`, or a reason of ``PlannerError``. Empty as long as nobody was asked."""
    since: int = 0
    """In Unix milliseconds, when it began to work, or not to work any more. In between nobody was
    asked, or it was the same."""

    def then(self, came: str, now: int) -> LastWord:
        """After this has come of the next one."""

        if self.came in STAYS and came in _SAYS_NOTHING:
            return self
        same = bool(self.came) and (self.came == WORKS) is (came == WORKS)
        return replace(self, came=came) if same else LastWord(came, now)

    @property
    def is_trouble(self) -> bool:
        return self.came not in ("", WORKS)


__all__ = ["AN_HOUR", "A_QUESTION_SHOWS", "STAYS", "WORKS", "LastWord"]
