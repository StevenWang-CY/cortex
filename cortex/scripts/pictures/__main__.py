"""Make every picture in ``docs/pictures``.

Usage::

    python -m cortex.scripts.pictures           # write
    python -m cortex.scripts.pictures --check   # fail if one is out of date
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from cortex.scripts.pictures import architecture, day, protocol, undo
from cortex.scripts.pictures.ink import is_current

ROOT = Path(__file__).resolve().parents[3]
PICTURES = ROOT / "docs" / "pictures"


def outputs() -> dict[Path, str]:
    made = {
        **architecture.pictures(), **day.pictures(), **protocol.pictures(), **undo.pictures(),
    }  # fmt: skip
    return {PICTURES / name: text for name, text in made.items()}


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--check", action="store_true", help="only compare")
    check = parser.parse_args(arguments).check
    stale = [(path, text) for path, text in outputs().items() if not is_current(path, text)]
    for path, text in stale:
        if not check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        print(f"{'out of date' if check else 'wrote'}: {path.relative_to(ROOT)}")
    return 1 if check and stale else 0


if __name__ == "__main__":
    sys.exit(main())
