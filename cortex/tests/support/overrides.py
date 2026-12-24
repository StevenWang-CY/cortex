"""Every function of ours that stands in the place of one of Qt's, in the whole desktop app."""

from __future__ import annotations

import importlib
import pkgutil
import sys
from collections.abc import Iterator
from typing import Any

from cortex.apps import desktop_shell

_ONLY_WE_CALL = {"setText", "hide", "raise_"}
"""Qt has these as well, and never asks for ours: they are not virtual."""
_NEED_A_MAC = {f"{desktop_shell.__name__}.app.{name}" for name in ("at_login", "lid", "mac")}


def overrides() -> Iterator[tuple[type, str, Any]]:
    """The class, the name, and what it does."""

    for found in pkgutil.walk_packages(desktop_shell.__path__, f"{desktop_shell.__name__}."):
        if found.name in _NEED_A_MAC and sys.platform != "darwin":
            continue
        for one in vars(importlib.import_module(found.name)).values():
            if not isinstance(one, type) or one.__module__ != found.name:
                continue
            of_qt = next((base for base in one.__mro__ if base.__module__.startswith("PySide6.")), object)
            for name, does in vars(one).items():
                ours = callable(does) and not name.startswith("__") and name not in _ONLY_WE_CALL
                if ours and hasattr(of_qt, name):
                    yield one, name, does


__all__ = ["overrides"]
