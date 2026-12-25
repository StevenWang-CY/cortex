"""Every reason why there is no answer from Claude, and whether anything had left this Mac by then.

Of a request that somebody has read and sent, that is the first thing they want to know. If it was
tried twice, the first time may have gone although the second did not. ``PlannerError.went`` is about
both.

=========================  =================================================  ======
Reason                     What it means                                      It went
=========================  =================================================  ======
``claude_is_off``          Nobody has switched it on.                         no
``credentials_missing``    There is no key, or no sign-in.                    no
``keychain_silent``        There may be a key, and the Keychain says nothing. no
``project_missing``        Google asks which project pays, and nobody knows.  no
``not_allowed``            Nobody had read it, and nobody has said "Go        no
                           ahead",
``other_terms``            or only for an older list of what may go,          no
``with_the_code``          or without the code in sight,                      no
``another_receiver``       or for somebody else who was to get it,            no
``kept_longer``            or for a shorter time there.                       no
``paused``                 Nobody had read it, and Cortex is paused,          no
``others_can_see``         or others can see this screen,                     no
``held_a_secret``          or something in it was taken for a secret.         no
``budget_reached``         It could cost more than the limit leaves.          no
``out_of_touch``           The other Macs cannot be reached, so nobody knows  no
                           what is left of the limit.
``budget_elsewhere``       What is left of it is still with another Mac.      no
``budget_unaccountable``   Nobody keeps account of what is spent.             no
``not_written_down``       It does not stand in the list of what goes.        no
``no_connection``          The provider was not reached.                      no
``broken_off``             Somebody has taken it back, or Cortex ends.        either
``out_of_time``            It took longer than anybody wanted to wait.        either
``no_answer``              The connection broke before the answer was there.  yes
``auth_error``             The key was refused, or may not do this.           yes
``workspace_missing``      The key is for a whole organization, and nobody    yes
                           knows for which part of it somebody asks.
``retention_too_short``    The model is only for those who let what is sent   yes
                           be kept for 30 days, and the account does not.
``account_limit``          The account has no money left, or a limit of its   yes
                           own is reached.
``model_unavailable``      The provider does not have the model for this key. yes
``bad_request``            The other side did not take it.                    yes
``busy``                   The provider has too much to do.                   yes
``server_error``           The provider made a mistake.                       yes
``refusal``                Claude did not want to answer.                     yes
``max_tokens_truncated``   The answer broke off in the middle.                yes
``invalid_response``       Nobody can read the answer.                        yes
``unusable``               Cortex can read it, and would not show it.         yes
``no_step``                Claude knows nothing that would help more.         yes
``failed``                 Cortex itself made a mistake.                      either
=========================  =================================================  ======
"""

from __future__ import annotations

from typing import Final

FOR_A_CARD: Final = 8.0
"""Seconds. What was noticed is not true for ever, and the rule has a suggestion of its own."""
AFTER_SEND: Final = 30.0
"""Seconds. Whoever has read a request and pressed Send wants the answer to that one."""

READY: Final = "ready"
"""Claude could be asked now. Otherwise one of the first four reasons says why not."""
CLAUDE_IS_OFF: Final = "claude_is_off"
NO_KEY: Final = "credentials_missing"
KEYCHAIN_SILENT: Final = "keychain_silent"
NO_PROJECT: Final = "project_missing"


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


__all__ = [
    "AFTER_SEND", "CLAUDE_IS_OFF", "FOR_A_CARD", "KEYCHAIN_SILENT", "NO_KEY", "NO_PROJECT", "READY",
    "PlannerError",
]  # fmt: skip
