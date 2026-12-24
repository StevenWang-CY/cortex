"""How large everything in the app is. No Qt: this is read before there is any."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, Final

SIZES: Final[Mapping[str, str]] = MappingProxyType({"Normal": "", "Larger": "1.25", "Largest": "1.5"})
"""What somebody chooses, and by how much Qt then draws every length and every letter larger. It
reads that once, before the application is made."""
_KEY: Final = "size"


def chosen_size(kept: Mapping[str, Any]) -> str:
    """One of the names. Whatever else is kept there is nobody's choice."""

    name = kept.get(_KEY)
    return name if isinstance(name, str) and name in SIZES else "Normal"


def choose_size(kept: Any, name: str) -> None:
    kept[_KEY] = name


__all__ = ["SIZES", "choose_size", "chosen_size"]
