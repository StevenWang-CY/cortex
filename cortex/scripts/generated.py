"""Everything in this repository that a program wrote: write it again, or compare.

Usage::

    python -m cortex.scripts.generated                   # write all of it
    python -m cortex.scripts.generated --check           # fail if any of it is out of date
    python -m cortex.scripts.generated --check views     # only this one
    python -m cortex.scripts.generated --check a.py b.md # what follows from these files

Whoever changes a source finds in ``MADE`` what follows from it. The icons are not
among them, because only a Mac can pack them: ``python -m cortex.scripts.draw_icons``.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AT_ONCE = 3


@dataclass(frozen=True, slots=True)
class Made:
    """Files that follow from others."""

    name: str
    module: str
    makes: str
    of: str
    """A pattern for the files it follows from, and for those it writes."""
    write: tuple[str, ...] = ()


MADE = (
    Made(
        "types", "generate_ts_schemas", "the TypeScript types of every message",
        r"cortex/libs/schemas/.*\.py|.*/generated/cortex_schemas\.d\.ts",
    ),
    Made(
        "design", "sync_design", "colours, type and motion for Qt and for the web",
        r"cortex/libs/design/design\.yaml|.*/(theme/tokens\.py|ui/tokens\.css)",
    ),
    Made(
        "letters", "cut_voice", "the letters of other languages for browser and editor",
        r"cortex/assets/fonts/.*\.ttf|cortex/libs/design/design\.yaml|cortex/scripts/cut_voice\.py"
        r"|cortex/apps/shared/src/ui/(letters\.css|fonts/.*\.woff)",
    ),
    Made(
        "views", "generate_view_contracts", "one document for every state a surface can show",
        r"cortex/(libs/schemas/views|libs/design/.*|services/presentation/.*)\.py"
        r"|contracts/(views|timetable)\.json",
    ),
    Made(
        "greeting", "generate_greeting_vectors", "proofs that both sides of the door make alike",
        r"cortex/libs/auth/greeting\.py|cortex/libs/schemas/protocol\.py|cortex/libs/config/ports\.py"
        r"|cortex/scripts/generate_greeting_vectors\.py|contracts/greeting\.json",
    ),
    Made(
        "participant", "generate_participant_vectors", "stories every participant ends alike",
        r"packages/countermand/src/.*\.py|cortex/libs/schemas/.*\.py|contracts/participant/.*"
        r"|cortex/scripts/(participant_stories|generate_participant_vectors)\.py",
    ),
    Made(
        "relay", "generate_relay_vectors", "sessions both relays answer to the byte",
        r"cortex/link/.*\.py|cortex/tests/simulation/.*\.py|contracts/link/.*",
    ),
    Made(
        "pictures", "pictures", "the pictures in the documentation",
        r"cortex/link/.*\.py|cortex/scripts/pictures/.*|cortex/tests/simulation/.*\.py"
        r"|packages/countermand/src/.*\.py|docs/pictures/.*",
    ),
    Made(
        "interfaces", "sync_interfaces", "the tables of every message and every route",
        r"cortex/libs/schemas/.*\.py|cortex/services/(reception|following/letters|api_gateway/\w*routes)\.py"
        r"|cortex/apps/(browser_extension/worker/routes/frames\.ts|vscode_extension/src/extension\.ts"
        r"|desktop_shell/app/presenter\.py)|cortex/scripts/sync_interfaces\.py|docs/interfaces\.md",
    ),
    Made(
        "settings", "sync_config_docs", "the page of all settings and .env.example",
        r"cortex/libs/config/.*|docs/settings\.md|cortex/\.env\.example",
        write=("--apply",),
    ),
    Made(
        "needs", "sync_relay", "what a relay needs that runs by itself",
        r"cortex/uv\.lock|relay/requirements\.txt|cortex/scripts/sync_relay\.py",
    ),
    Made(
        "versions", "sync_versions", "the version in every manifest",
        r"cortex/pyproject\.toml|.*/package(-lock)?\.json|cortex/_version\.py",
        write=("--apply",),
    ),
)


def chosen(words: Sequence[str]) -> list[Made]:
    """The ones that are named, or that follow from the files that are named."""

    if not words:
        return list(MADE)
    return [
        made for made in MADE
        if made.name in words or any(re.fullmatch(made.of, word) for word in words)
    ]


def run(made: Made, check: bool) -> tuple[Made, subprocess.CompletedProcess[str]]:
    flags = ("--check",) if check else made.write
    command = [sys.executable, "-m", f"cortex.scripts.{made.module}", *flags]
    return made, subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--check", action="store_true", help="write nothing")
    parser.add_argument("words", nargs="*", help=", ".join(made.name for made in MADE))
    asked = parser.parse_args(arguments)
    wrong = 0
    with ThreadPoolExecutor(AT_ONCE if asked.check else 1) as pool:
        for made, done in pool.map(lambda made: run(made, asked.check), chosen(asked.words)):
            good = done.returncode == 0
            print(f"{'ok ' if good else 'OUT OF DATE' if asked.check else 'FAILED'}  {made.name}: {made.makes}")
            if not good:
                wrong += 1
                print((done.stdout + done.stderr).strip(), file=sys.stderr)
    if wrong and asked.check:
        print("Run `make generate` and look at the difference.", file=sys.stderr)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
