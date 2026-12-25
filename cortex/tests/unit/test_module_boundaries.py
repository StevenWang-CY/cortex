"""Nothing imports what comes after it.

The order is ``application``, ``libs``, ``storage``, ``link``, ``services``, ``apps``. The core of the
link does without a clock, a socket and a disk, because the simulation runs that very code, and the
undo library knows nothing of Cortex at all.

The imports are read from the syntax, so a word in a comment counts for nothing. Tests and scripts may
reach wherever they like.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

CORTEX = Path(__file__).resolve().parents[2]
LAYERS = ("application", "libs", "storage", "link", "services", "apps")
NOT_OURS = {"__pycache__", ".venv", "node_modules", "build"}


def files(folder: Path) -> list[Path]:
    return [path for path in sorted(folder.rglob("*.py")) if not NOT_OURS & set(path.parts)]


def imports(path: Path) -> list[str]:
    """The whole name of every module that this one asks for, wherever in it that is."""

    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            assert not node.level, f"{path.name}: names are written out, so that one finds them"
            names += [node.module or "", *(f"{node.module}.{alias.name}" for alias in node.names)]
        elif isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
    return names


@pytest.mark.parametrize("layer", LAYERS)
def test_nothing_imports_what_comes_after_it(layer: str) -> None:
    after = tuple(f"cortex.{later}" for later in LAYERS[LAYERS.index(layer) + 1 :])
    found = {
        f"{path.relative_to(CORTEX)} imports {name}"
        for path in files(CORTEX / layer)
        for name in imports(path)
        if any(name == later or name.startswith(f"{later}.") for later in after)
    }
    assert files(CORTEX / layer) and not found, "\n".join(sorted(found))


LINK_SHELLS = {
    # The modules that do input and output, and what of Cortex each may reach. Whoever opens
    # the socket knows no disk, and whoever reads the Keychain knows neither.
    "service.py": ("cortex.application", "cortex.libs", "cortex.link", "cortex.storage"),
    "account.py": ("cortex.application", "cortex.libs", "cortex.link", "cortex.storage"),
    "limits.py": ("cortex.libs.ports.spending", "cortex.link", "cortex.storage"),
    "at_hand.py": ("cortex.application", "cortex.link"),
    "letting_in.py": ("cortex.application", "cortex.link", "cortex.storage"),
    "driver.py": ("cortex.application", "cortex.link", "cortex.storage"),
    "connection.py": ("cortex.libs.utils.hanging_up", "cortex.link"),
    "vault.py": ("cortex.libs", "cortex.link"),
    "server.py": ("cortex.link",),
}

# Anything here would let time, luck or the outside world into code that must
# answer the same way every time. Keys and nonces are the one exception: they
# are drawn in ``envelope.py`` and, for challenges, handed to the relay.
IMPURE = {
    "asyncio", "http", "httpx", "keyring", "logging", "os", "pathlib", "random", "requests",
    "select", "signal", "socket", "sqlite3", "ssl", "subprocess", "threading", "time",
    "urllib", "websockets",
}


def test_the_link_is_pure_except_for_its_shell() -> None:
    link = CORTEX / "link"
    found: list[str] = []
    for path in files(link):
        allowed = LINK_SHELLS.get(path.name)
        for name in imports(path):
            if allowed is not None:
                if name.startswith("cortex.") and not name.startswith(allowed):
                    found.append(f"{path.name} imports {name}")
                continue
            if name.startswith("cortex.") and not name.startswith("cortex.link"):
                found.append(f"{path.name} imports {name}")
            if name.split(".")[0] in IMPURE and (path.name, name) != ("envelope.py", "os"):
                found.append(f"{path.name} imports {name}")
    assert not found, "cortex.link must stay pure:\n  " + "\n  ".join(found)


def test_the_undo_library_stands_alone() -> None:
    source = CORTEX.parent / "packages" / "countermand" / "src"
    found = [
        f"{path.name} imports {name}"
        for path in files(source)
        for name in imports(path)
        if name.split(".")[0] not in sys.stdlib_module_names | {"countermand"}
    ]
    assert not found, "countermand uses the standard library only:\n  " + "\n  ".join(found)
