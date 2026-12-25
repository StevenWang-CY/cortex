"""Write down greetings, so that both sides of the door make the same proofs.

Cortex proves in Python that it knows the key of this Mac, and a browser or an editor proves it in
TypeScript. If the texts that they do it over differ in one letter, nobody is let in any more.
``contracts/greeting.json`` holds some of them with what each side has to say. The tests in
``packages/countermand/ts/test/greeting.test.ts`` make every one again.

Usage::

    python -m cortex.scripts.generate_greeting_vectors            # write
    python -m cortex.scripts.generate_greeting_vectors --check    # fail if out of date
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from cortex.libs.auth.greeting import Greeting, address
from cortex.libs.config.ports import WEBSOCKET_PORT
from cortex.libs.schemas.protocol import CURRENT_PROTOCOL_VERSION

CONTRACT = Path(__file__).resolve().parents[2] / "contracts" / "greeting.json"

DAY = 86_400_000


def _number(name: str) -> str:
    """One that looks like any other, and is the same each time. In life nobody can know it before."""

    return hashlib.sha256(name.encode()).hexdigest()


KEY = _number("a key for this file")

EXAMPLES: tuple[tuple[str, str, str, int], ...] = (
    ("a browser reaches a Cortex that has run for a day", KEY, address("127.0.0.1", WEBSOCKET_PORT), DAY),
    ("an editor reaches one that has only just begun", KEY, address("127.0.0.1", WEBSOCKET_PORT), 0),
    ("somebody has moved it to another address of this Mac", KEY, address("::1", 65_535), 1),
    ("it has run for as long as a number can be written", KEY, address("127.0.0.1", 1), 2**53 - 1),
    ("the key is what stands in the file, whatever that is", "k" * 43, address("127.0.0.1", 80), DAY),
)


def contents() -> str:
    greetings = []
    for number, (what, key, at, listening_ms) in enumerate(EXAMPLES):
        greeting = Greeting(
            CURRENT_PROTOCOL_VERSION, _number(f"client {number}"), _number(f"cortex {number}"),
            at, listening_ms,
        )  # fmt: skip
        greetings.append({
            "what": what,
            "key": key,
            "agreed": asdict(greeting),
            "cortex": {"text": greeting.text("cortex"), "proof": greeting.proof(key, "cortex")},
            "client": {"text": greeting.text("client"), "proof": greeting.proof(key, "client")},
        })
    return json.dumps({"greetings": greetings}, indent=2) + "\n"


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--check", action="store_true", help="fail if the file is out of date")
    check = parser.parse_args(arguments).check
    fresh = contents()
    if CONTRACT.exists() and CONTRACT.read_text(encoding="utf-8") == fresh:
        return 0
    if check:
        print("contracts/greeting.json is out of date", file=sys.stderr)
        return 1
    CONTRACT.write_text(fresh, encoding="utf-8")
    print("wrote contracts/greeting.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
