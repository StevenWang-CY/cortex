"""Whether something is about a goal, by the words in its name.

Nobody here understands a language. Small words are left out, and short ones are not: SQL and Go say
what something is about. Chinese, Japanese and Korean are read two letters at a time.
"""

from __future__ import annotations

import re

from cortex.link.shared import goal_key

_SMALL = frozenset(
    "a an and at by for from how i in into is it my of on or our that the this to we what with you"
    " your".split()
)
"""Words that say nothing about what somebody is at."""
_EAST = "\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af"
_RUN = re.compile(rf"[{_EAST}]+|(?:(?![{_EAST}])[\w+#])+")
_ENDING = re.compile(r"['’]\w{1,2}\b")


def is_the_same_goal(one: str, other: str) -> bool:
    """One name has every word of the other: "Write the parser" goes on with "Parser". If each has a
    word that the other lacks, a number for example, they are two goals."""

    these, those = _words(one), _words(other)
    alike = bool(these and those) and (these <= those or those <= these)
    return alike or goal_key(one) == goal_key(other)


def is_about(name: str, goal: str) -> bool:
    """They have a word in common. That "Episode 3" and "Write chapter 3" have a number in common
    says nothing."""

    return any(not word.isdecimal() for word in _words(name) & _words(goal))


def _words(name: str) -> frozenset[str]:
    runs = _RUN.findall(_ENDING.sub("", goal_key(name)))
    return frozenset(word for run in runs for word in _read(run)) - _SMALL


def _read(run: str) -> list[str]:
    if re.match(f"[{_EAST}]", run):
        return [run[at : at + 2] for at in range(len(run) - 1)] or [run]
    # "Invoices" are about an invoice, and CSS is about no "cs".
    return [run[:-1] if len(run) > 3 and run.endswith("s") else run]


__all__ = ["is_about", "is_the_same_goal"]
