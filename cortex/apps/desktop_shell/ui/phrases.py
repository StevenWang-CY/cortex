"""Words of scripts that put no space between them. The twin of ``phrases.tsx``."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from types import ModuleType
from typing import Final

JOINER: Final = "\u2060"
"""Takes no room and keeps a line from ending where it stands."""

_LETTERS: Final = "\u2e80-\u2fdf\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef"
HAN: Final = re.compile(f"[{_LETTERS}][{_LETTERS}{JOINER}]*")
"""Chinese and Japanese, words held together included."""
_KEYS: Final = re.compile(r"\b(?:Shift|Control|Option|Command)-(?=\w)")


def with_keys_together(text: str) -> str:
    """Keys that are pressed together stay in one line: "Shift-Command-P"."""

    return _KEYS.sub(rf"\g<0>{JOINER}", text)


@lru_cache(maxsize=64)
def held_together(text: str) -> str:
    """``text`` with joiners inside its Chinese and Japanese words.

    A line may end after any letter in these scripts, and a large title then ends in
    the middle of a word. macOS knows where the words begin. Without it the text stays
    as it is.
    """

    begins = word_starts(text)
    if not begins:
        return text
    letters = list(text)
    whole = letters[:1]
    for at in range(1, len(letters)):
        before, after = letters[at - 1], letters[at]
        inside = at not in begins and not before.isspace() and not after.isspace()
        if inside and (HAN.match(before) or HAN.match(after)):
            whole.append(JOINER)
        whole.append(after)
    return "".join(whole)


def word_starts(text: str) -> set[int]:
    """Where a new line may begin in Chinese or Japanese ``text``: before a word, and before
    what opens in front of one. Nowhere, if nobody can tell or there is none of either."""

    system = _foundation()
    if system is None or not HAN.search(text):
        return set()
    begins = set()
    for at in _words(text, system):
        while at and _opens(text[at - 1]):
            at -= 1
        begins.add(at)
    return begins


def _opens(letter: str) -> bool:
    """A bracket or a quotation mark that belongs to what follows it."""

    return unicodedata.category(letter) in ("Ps", "Pi")


def _words(text: str, system: ModuleType) -> list[int]:
    """Where the words begin. macOS counts in units of sixteen bits, and an emoji is two of them."""

    places, at = {}, 0
    for index, letter in enumerate(text):
        places[at] = index
        at += 2 if letter > "\uffff" else 1
    tokens = system.CFStringTokenizerCreate(
        None, text, system.CFRangeMake(0, at), system.kCFStringTokenizerUnitWord, None
    )
    begins = []
    while system.CFStringTokenizerAdvanceToNextToken(tokens) != system.kCFStringTokenizerTokenNone:
        begins.append(places[system.CFStringTokenizerGetCurrentTokenRange(tokens).location])
    return begins


@lru_cache(maxsize=1)
def _foundation() -> ModuleType | None:
    try:
        import Foundation
    except ImportError:
        return None
    module: ModuleType = Foundation
    return module
