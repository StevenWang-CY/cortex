"""The browsers and editors that Cortex can work with, and what is peculiar to each."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

Kind = Literal["browser", "editor"]


@dataclass(frozen=True, slots=True)
class Program:
    """One that Cortex can work with."""

    id: str
    name: str
    kind: Kind
    bundle: str
    """What it is called in the folder of applications."""
    maker_calls_it: str
    """The name under which macOS finds it wherever it is."""
    speaks_as: str
    """As what its extension comes to Cortex. All editors say the same, and their name with it."""
    page: str = ""
    """Of a browser: the address of its page about extensions."""
    switch_at: str = ""
    """Of a browser: where on that page the switch for developers is."""
    keeps: str = ""
    """Of an editor: the folder in the person's home in which its extensions are."""
    tool: str = ""
    """Of an editor: the command inside its bundle that installs an extension."""

    @property
    def full_name(self) -> str:
        """What it calls itself."""

        return self.bundle.removesuffix(".app")


KNOWN: Final = (
    Program(
        "chrome", "Chrome", "browser", "Google Chrome.app", "com.google.Chrome", "chrome",
        page="chrome://extensions", switch_at="at the top right",
    ),
    Program(
        "edge", "Edge", "browser", "Microsoft Edge.app", "com.microsoft.edgemac", "edge",
        page="edge://extensions", switch_at="at the left",
    ),
    Program(
        "vscode", "VS Code", "editor", "Visual Studio Code.app", "com.microsoft.VSCode", "vscode",
        keeps=".vscode", tool="code",
    ),
    Program(
        "insiders", "VS Code Insiders", "editor", "Visual Studio Code - Insiders.app",
        "com.microsoft.VSCodeInsiders", "vscode", keeps=".vscode-insiders", tool="code-insiders",
    ),
    Program(
        "cursor", "Cursor", "editor", "Cursor.app", "com.todesktop.230313mzl4w4u92", "vscode",
        keeps=".cursor", tool="cursor",
    ),
    Program(
        "vscodium", "VSCodium", "editor", "VSCodium.app", "com.vscodium", "vscode",
        keeps=".vscode-oss", tool="codium",
    ),
)


__all__ = ["KNOWN", "Kind", "Program"]
