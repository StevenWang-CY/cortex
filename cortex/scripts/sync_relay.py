"""What a relay needs of others, for whoever runs one by itself: ``relay/requirements.txt``.

    python -m cortex.scripts.sync_relay            write it
    python -m cortex.scripts.sync_relay --check    fail if it is out of date

It is a part of ``cortex/uv.lock``, so a relay runs with what Cortex was tested with. The fingerprints
are from there as well, and pip takes nothing else that goes by the same name.
"""

from __future__ import annotations

import argparse
import sys
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

ROOT: Final = Path(__file__).resolve().parents[2]
LOCK: Final = ROOT / "cortex" / "uv.lock"
MADE: Final = ROOT / "relay" / "requirements.txt"
NEEDS: Final = ("cryptography", "websockets")
"""What ``cortex.link.server`` and whatever that uses import from others."""

_HEAD: Final = """\
# What the relay needs beside Python 3.11 or newer, out of cortex/uv.lock.
# Written by `python -m cortex.scripts.sync_relay`. Do not edit it by hand.
"""


def requirements() -> str:
    locked = {
        package["name"]: package for package in tomllib.loads(LOCK.read_text(encoding="utf-8"))["package"]
    }
    needed: dict[str, Mapping[str, Any]] = {}
    to_see = [*NEEDS]
    while to_see:
        if (name := to_see.pop()) not in needed:
            needed[name] = locked[name]
            to_see += [other["name"] for other in locked[name].get("dependencies", ())]
    return _HEAD + "".join(_with_fingerprints(needed[name]) for name in sorted(needed))


def _with_fingerprints(package: Mapping[str, Any]) -> str:
    files = [package["sdist"], *package.get("wheels", ())]
    prints = sorted({file["hash"] for file in files})
    return " \\\n    ".join([f"{package['name']}=={package['version']}", *(f"--hash={one}" for one in prints)]) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--check", action="store_true", help="write nothing")
    wanted = requirements()
    if not parser.parse_args().check:
        MADE.write_text(wanted, encoding="utf-8")
    elif not MADE.is_file() or MADE.read_text(encoding="utf-8") != wanted:
        print(f"{MADE.relative_to(ROOT)} is out of date", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
