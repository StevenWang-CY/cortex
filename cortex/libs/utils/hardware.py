"""Which computer this is: its number, and what people would call it.

Neither says whose it is. The number stays for as long as the computer exists, whatever is on
its disk, so whoever finds another one knows that everything here was copied from elsewhere.
"""

from __future__ import annotations

import ctypes
import json
import platform
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

_WITHIN = 10.0
"""Seconds. macOS describes itself in a fifth of one."""


@dataclass(frozen=True, slots=True)
class Computer:
    name: str
    """``Mac Studio``."""
    chip: str = ""
    """``Apple M2 Max``."""


def number() -> str:
    """Empty if nobody can tell."""

    if sys.platform != "darwin":
        try:
            return Path("/etc/machine-id").read_text(encoding="ascii").strip()
        except OSError:
            return ""

    class Patience(ctypes.Structure):
        _fields_ = [("seconds", ctypes.c_long), ("nanoseconds", ctypes.c_long)]

    found = (ctypes.c_ubyte * 16)()
    failed = ctypes.CDLL(None).gethostuuid(found, ctypes.byref(Patience(1, 0)))
    return "" if failed else bytes(found).hex()


def computer() -> Computer:
    """What macOS calls it. Without an answer in time it is what its maker calls it: ``Mac14,13``.

    This starts a program and waits for it, so it does not belong into an event loop.
    """

    try:
        said = subprocess.run(
            ["/usr/sbin/system_profiler", "-json", "SPHardwareDataType"],
            capture_output=True, check=True, timeout=_WITHIN,
        ).stdout  # fmt: skip
        about = json.loads(said)["SPHardwareDataType"][0]
        return Computer(
            str(about["machine_name"]), str(about.get("chip_type") or about.get("cpu_type") or "")
        )
    except (OSError, subprocess.SubprocessError, ValueError, LookupError, TypeError):
        return Computer(_model() or "Mac")


def _model() -> str:
    if sys.platform != "darwin":
        return platform.machine()
    name, size = ctypes.create_string_buffer(64), ctypes.c_size_t(64)
    failed = ctypes.CDLL(None).sysctlbyname(b"hw.model", name, ctypes.byref(size), None, 0)
    return "" if failed else name.value.decode("ascii", "replace")


__all__ = ["Computer", "computer", "number"]
