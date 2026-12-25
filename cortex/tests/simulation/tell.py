"""Plant a mistake in the link and hear the shortest story that shows it.

Usage::

    python -m cortex.tests.simulation.tell                    # the mistakes there are
    python -m cortex.tests.simulation.tell yes to two         # words from the name of one
    python -m cortex.tests.simulation.tell --seed 7 --macs 3  # an ordinary run, no mistake

Every column is a machine and every line a moment. ``floor >`` leaves a machine,
``> floor`` arrives there. The same words tell the same story every time.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Iterable, Sequence
from contextlib import nullcontext

from countermand.lab import Note, Weather, explore
from countermand.lab.world import lanes

from cortex.tests.simulation.calm import Calm
from cortex.tests.simulation.macs import LinkStory
from cortex.tests.simulation.mistakes import FOUND_BY_A_SCENE, FOUND_BY_LUCK

ROUTINE = {"share", "presence", "kept", "fetch", "read", "prove", "hello", "welcome"}
WIDTH = 24


def by_luck(seeds: range, macs: int, promises: Iterable[str] = ()) -> tuple[str, Sequence[Note]]:
    """Look through random stories, and shorten the first that breaks a promise."""

    findings = explore(
        lambda tape: LinkStory(tape, Weather(crash=0.02), macs=macs),
        seeds=seeds, steps=150, until=set(promises),
    )
    for failure in findings.failures.values():
        said = f"{failure.promise}: {failure.detail}\nseed {failure.seed}, story {findings.runs}"
        return said, failure.notes
    return f"{findings.runs} stories told, and every promise held", ()


def by_scene(name: str) -> tuple[str, Sequence[Note]]:
    """Play the scene that was written for this mistake."""

    told: list[Calm] = []
    begin = Calm.__init__

    def remember(self: Calm, *arguments: object, **more: object) -> None:
        begin(self, *arguments, **more)
        told.append(self)

    Calm.__init__ = remember  # type: ignore[method-assign]
    try:
        FOUND_BY_A_SCENE[name][1]()
    except AssertionError as error:
        return str(error).partition("\n")[0] or "the scene went wrong", told[-1].world.notes
    finally:
        Calm.__init__ = begin  # type: ignore[method-assign]
    return "the scene went as it should", ()


def timetable(notes: Sequence[Note], *, routine: bool) -> str:
    """The notes in columns, one for each machine."""

    kept = [note for note in notes if routine or note.flight is None or note.text not in ROUTINE]
    names = sorted(lanes(kept), key=lambda name: (name == "relay", name))
    lines = [f"{'':8}" + "".join(f"{name:{WIDTH}}" for name in names)]
    before = ""
    for note in kept:
        minutes, rest = divmod(note.at, 60_000)
        time = f"{minutes}:{rest / 1_000:04.1f}"
        said = {"send": f"{note.text} >", "arrive": f"> {note.text}", "lost": f"{note.text} (lost)"}
        text = said.get(note.kind, note.text) if note.flight else note.text
        column = names.index(note.who) * WIDTH
        lines.append(f"{time if time != before else '':>7} {'':{column}}{text}")
        before = time
    return "\n".join(line.rstrip() for line in lines)


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("words", nargs="*", help="words from the name of a mistake")
    parser.add_argument("--seed", type=int, help="where to begin looking")
    parser.add_argument("--macs", type=int, default=2)
    parser.add_argument("--all", action="store_true", help="routine letters as well")
    asked = parser.parse_args(arguments)
    names = [*FOUND_BY_LUCK, *FOUND_BY_A_SCENE]
    words = " ".join(asked.words).casefold()
    meant = [name for name in names if words and words in name.casefold()]
    if asked.seed is None and len(meant) != 1:
        print("Which mistake? Any words that only one of them has:\n")
        print("\n".join(f"  {name}" for name in (meant or names)))
        return 2 if words else 0
    name = meant[0] if meant else ""
    plant = {**FOUND_BY_LUCK, **FOUND_BY_A_SCENE}[name][0] if name else nullcontext
    with plant():
        if name in FOUND_BY_A_SCENE:
            said, notes = by_scene(name)
        else:
            first = 0 if asked.seed is None else asked.seed
            seeds = range(first, first + 2_000) if name else range(first, first + 1)
            said, notes = by_luck(seeds, asked.macs, FOUND_BY_LUCK[name][1] if name else ())
    print(f"The mistake: {name}.\n" if name else "No mistake.\n")
    if notes:
        print(timetable(notes, routine=asked.all) + "\n")
    print(said)
    return 0


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    sys.exit(main())
