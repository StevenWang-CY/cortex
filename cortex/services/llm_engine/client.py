"""What the rest of Cortex knows of Claude: it writes a plan, or there is none, and why.

Every reason says as well whether that request had left this Mac. Of a request that somebody has
read and sent, that is the first thing they want to know. If it was tried twice, the first time
may have gone although the second did not. ``PlannerError.went`` is about both.

=============================  =================================================  ======
Reason                         What it means                                      It went
=============================  =================================================  ======
``claude_is_off``              Nobody has switched it on.                         no
``external_context_disabled``  Or not under the terms that hold now.              no
``credentials_missing``        There is no key, or no sign-in.                    no
``keychain_silent``            There may be a key, and the Keychain says nothing. no
``project_missing``            Google asks which project pays, and nobody knows.  no
``context_preview_...``        It was not shown, or not confirmed, or too late.   no
``other_terms``                Nobody had read it. Somebody has said "Go ahead"   no
                               for an older list of what may go,
``another_receiver``           or for somebody else who was to get it,            no
``nothing_noticed``            or without what was noticed among it.              no
``paused``                     Nobody had read it, and Cortex is paused,          no
``others_can_see``             or others can see this screen,                     no
``held_a_secret``              or something in it looked like a secret,           no
``too_long``                   or it was longer than anybody reads.               no
``budget_reached``             It could cost more than the limit leaves.          no
``budget_unaccountable``       Nobody keeps account of what is spent.             no
``not_written_down``           It cannot be written down that it goes.            no
``no_connection``              The provider was not reached.                      no
``broken_off``                 Somebody has taken it back, or Cortex ends.        either
``out_of_time``                It took longer than anybody wanted to wait.        either
``no_answer``                  The connection broke before the answer was there.  yes
``auth_error``                 The key was refused, or may not do this.           yes
``workspace_missing``          The key is for a whole organization, and nobody    yes
                               knows for which part of it somebody asks.
``retention_too_short``        The model is only for those who let what is sent   yes
                               be kept for 30 days, and the account does not.
``account_limit``              The account has no money left, or a limit of its   yes
                               own is reached.
``model_unavailable``          The provider does not have the model for this key. yes
``bad_request``                It was turned away as it was.                      yes
``context_window_exceeded``    It was too long.                                   yes
``busy``                       The provider has too much to do.                   yes
``server_error``               The provider made a mistake.                       yes
``refusal``                    Claude did not want to answer.                     yes
``max_tokens_truncated``       The answer broke off in the middle.                yes
``invalid_response``           The answer cannot be used.                         yes
``failed``                     Cortex itself made a mistake.                      either
``no_step``                    Claude knows nothing that would help.              yes
=============================  =================================================  ======
"""

from __future__ import annotations

from typing import Final, Protocol, runtime_checkable

from cortex.libs.schemas.context import TaskContext
from cortex.libs.schemas.intervention import InterventionPlan
from cortex.services.llm_engine.facts import Facts

FOR_A_CARD: Final = 8.0
"""Seconds. What was noticed is not true for ever, and the rule has a suggestion of its own."""
AFTER_SEND: Final = 30.0
"""Seconds. Whoever has read a request and pressed Send wants the answer to that one."""

TRANSPORT_READY: Final = "ready"
TRANSPORT_DISABLED: Final = "external_context_disabled"
TRANSPORT_CREDENTIALS_MISSING: Final = "credentials_missing"
TRANSPORT_KEYCHAIN_SILENT: Final = "keychain_silent"
TRANSPORT_PROJECT_MISSING: Final = "project_missing"


class PlannerError(RuntimeError):
    """There is no plan. ``detail`` is for the log, and never from the person or a provider."""

    def __init__(
        self, reason: str, detail: str = "", *, went: bool = False, first: str = ""
    ) -> None:
        said = f"{reason}: {detail}" if detail else reason
        super().__init__(f"{said}, after {first}" if first else said)
        self.reason = reason
        self.went = went
        """Whether a request had left this Mac, or a part of one."""
        self.first = first
        """If it was tried twice, what the first time ended with."""


@runtime_checkable
class LLMClient(Protocol):
    async def write_plan(
        self, facts: Facts, context: TaskContext, *, within: float = FOR_A_CARD
    ) -> InterventionPlan:
        """Write a better plan for what was noticed, within so many seconds, if somebody has
        said that Claude may be asked for it without showing them first. Raises
        :class:`PlannerError`."""

    @property
    def transport_state(self) -> str:
        """``ready`` if Claude could be asked now, or in a word why not."""


class NoPlanner:
    """In use as long as nobody has switched Claude on."""

    transport_state = "claude_is_off"

    async def write_plan(
        self, facts: Facts, context: TaskContext, *, within: float = FOR_A_CARD
    ) -> InterventionPlan:
        raise PlannerError("claude_is_off")


__all__ = [
    "AFTER_SEND", "FOR_A_CARD", "TRANSPORT_CREDENTIALS_MISSING", "TRANSPORT_DISABLED",
    "TRANSPORT_KEYCHAIN_SILENT", "TRANSPORT_PROJECT_MISSING", "TRANSPORT_READY", "LLMClient",
    "NoPlanner", "PlannerError",
]  # fmt: skip
