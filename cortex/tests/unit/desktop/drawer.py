"""A Keychain for one test. Nothing of it gets into the one of this Mac."""

from __future__ import annotations

import threading

from cortex.apps.desktop_shell.views.claude.keychain import Kept
from cortex.libs.llm.providers import Provider

FROM_ANTHROPIC = "sk-ant-api03-" + "x1Y2" * 24
FOR_BEDROCK = "ABSK" + "x1Y2" * 24


class Drawer:
    """It has the keys of these providers from before, and remembers what it was asked."""

    def __init__(self, *from_before: str) -> None:
        self.kept: dict[str, str] = dict.fromkeys(from_before, "from before")
        self.open = True
        """Otherwise it takes nothing, and lets go of nothing."""
        self.why: Kept = "locked"
        """What it says then."""
        self.asked: list[str] = []
        self.gate: threading.Event | None = None
        """With one, nothing goes in or out before it opens."""
        self.thread = 0

    def there(self, provider: Provider) -> bool:
        self.asked.append(f"there? {provider.id}")
        return provider.id in self.kept

    def keep(self, provider: Provider, key: str) -> Kept:
        self._wait(f"keep {provider.id}")
        if not self.open:
            return self.why
        self.kept[provider.id] = key
        return "kept"

    def forget(self, provider: Provider) -> bool:
        self._wait(f"forget {provider.id}")
        if self.open:
            self.kept.pop(provider.id, None)
        return self.open

    def _wait(self, asked: str) -> None:
        self.asked.append(asked)
        self.thread = threading.get_ident()
        if self.gate is not None:
            self.gate.wait(5)


__all__ = ["FOR_BEDROCK", "FROM_ANTHROPIC", "Drawer"]
