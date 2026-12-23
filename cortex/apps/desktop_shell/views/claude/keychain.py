"""Where the keys for Claude are kept: in the Keychain of this Mac, under the names Cortex looks for."""

from __future__ import annotations

import logging
import subprocess
from typing import Final, Protocol

from cortex.libs.llm.keys import Keys
from cortex.libs.llm.providers import Provider
from cortex.libs.utils import secrets
from cortex.libs.utils.secrets import KeychainSilent

logger = logging.getLogger(__name__)

_WITHIN: Final = 60.0
"""Seconds. macOS may ask for a password first, and somebody has to find and type it."""


class Drawer(Protocol):
    """One key for each provider that takes one. Every call may have to wait for a person who is
    asked to unlock something."""

    def there(self, provider: Provider) -> bool:
        """Whether there is one. Nobody is asked anything for that. It outlives Cortex."""

    def keep(self, provider: Provider, key: str) -> bool:
        """Put it there, in place of the one before. Says whether it is there."""

    def forget(self, provider: Provider) -> bool:
        """Take it away. Says whether it is gone."""


class Keychain:
    def there(self, provider: Provider) -> bool:
        """Without ``-w`` nobody gets to see the key, this program included."""

        service, account = _place(provider)
        try:
            return subprocess.run(
                ["/usr/bin/security", "find-generic-password", "-s", service, "-a", account],
                capture_output=True, timeout=_WITHIN, check=False,
            ).returncode == 0
        except (OSError, subprocess.SubprocessError) as error:
            logger.warning("The Keychain does not answer: %s", type(error).__name__)
            return False

    def keep(self, provider: Provider, key: str) -> bool:
        try:
            secrets.keep(*_place(provider), key, within=_WITHIN)
        except KeychainSilent as silent:
            logger.warning("The Keychain has not taken a key: %s", silent)
            return False
        return True

    def forget(self, provider: Provider) -> bool:
        try:
            secrets.forget(*_place(provider), within=_WITHIN)
        except KeychainSilent as silent:
            logger.warning("The Keychain has not let go of a key: %s", silent)
            return False
        return True


def _place(provider: Provider) -> tuple[str, str]:
    opens = provider.opens
    assert isinstance(opens, Keys), f"{provider.name} goes by a sign-in"
    return opens.service, opens.account


__all__ = ["Drawer", "Keychain"]
