"""Takes out of a text what must not leave this Mac.

Paths are cut down to their last part and addresses to their site. Characters that cannot be
seen go, and whatever looks like a secret is replaced by a word that says what was there. Not
every secret looks like one, so this is no promise: the text is shown before it goes.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import PureWindowsPath
from typing import Final
from urllib.parse import urlsplit, urlunsplit

INVISIBLE: Final = re.compile("[\u061c\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]")
"""Characters of no width, and those that turn the order of others around."""

_POSIX_PATH: Final = re.compile(r"(?<![\w:/.])/(?:[^\s:'\"<>|/]+/)+[^\s:'\"<>|/]+")
"""At least two parts, from the root. What stands before it tells a path from the end of an
address: there it is a letter, a colon or another slash."""
_WINDOWS_PATH: Final = re.compile(r"(?i)(?<![\w])(?:[a-z]:\\|\\\\)[^\s:'\"<>|]+")
_NAME_AND_PASSWORD: Final = re.compile(
    r"(?P<scheme>[a-z][a-z0-9+.-]*://)(?P<userinfo>[^/@\s:]+:[^/@\s]+)@", re.IGNORECASE
)
_SECRETS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    (
        "PRIVATE_KEY",
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)",
            re.DOTALL,
        ),
    ),
    ("AWS_KEY", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("AWS_KEY", re.compile(r"\b(?:ABSK|bedrock-api-key-)[A-Za-z0-9+/=]{20,}")),
    (
        "GITHUB_TOKEN",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,255}|github_pat_[A-Za-z0-9_]{20,255})\b"),
    ),
    ("SLACK_TOKEN", re.compile(r"\bxox(?:a|b|p|r|s)-[A-Za-z0-9-]{10,}\b")),
    ("ANTHROPIC_KEY", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b")),
    ("API_KEY", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("GOOGLE_KEY", re.compile(r"\bAIza[A-Za-z0-9_-]{30,}")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
)
_NAMED_SECRET: Final = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?token|auth(?:orization)?|bearer|client[_-]?secret|password"
    r"|passwd|secret|token)(\s*[=:]\s*|\s+)([\"']?)([^\s\"',;]{8,})([\"']?)"
)
_LONG_WORD: Final = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9_+/=-]{24,}(?![A-Za-z0-9])")
_DISORDER: Final = 4.2
"""Bits for each letter. Words and names have less, and keys that were drawn by lot have more."""
_BEYOND: Final = 4_096
"""So much is read behind the end of what may go, so that a secret is known for one although it
goes on beyond that. A text of a million letters takes no longer than that."""


@dataclass(frozen=True, slots=True)
class RedactedText:
    value: str = field(repr=False)
    redactions: int


def redact_text(value: str, *, max_chars: int) -> RedactedText:
    """At most so much of a text, with every secret in it replaced, and how many there were."""

    text = _short_paths(without_invisible(value[: max_chars + _BEYOND]))
    text, found = _NAME_AND_PASSWORD.subn(r"\g<scheme>[REDACTED:URI_CREDENTIALS]@", text)
    for label, pattern in _SECRETS:
        text, count = pattern.subn(f"[REDACTED:{label}]", text)
        found += count

    def after_its_name(match: re.Match[str]) -> str:
        nonlocal found
        if "[REDACTED:" in match[0] or _is_only_talk(*match.group(1, 2, 4)):
            return match[0]
        found += 1
        return f"{match[1]}{match[2]}[REDACTED:SECRET]"

    def drawn_by_lot(match: re.Match[str]) -> str:
        nonlocal found
        if not _is_random(match[0]):
            return match[0]
        found += 1
        return "[REDACTED:HIGH_ENTROPY]"

    text = _LONG_WORD.sub(drawn_by_lot, _NAMED_SECRET.sub(after_its_name, text))
    return RedactedText(text[:max_chars], found)


def minimise_file_path(value: str) -> RedactedText:
    """The name of the file, without its folders."""

    return redact_text(_last_part(value), max_chars=160)


def minimise_url(value: str) -> RedactedText:
    """The site alone. A name, a password, the page and what was asked of it are gone."""

    try:
        parts = urlsplit(without_invisible(value).strip())
        scheme, port = parts.scheme.lower(), parts.port
        if scheme not in {"http", "https"} or not parts.hostname:
            return RedactedText("[URL OMITTED]", 0)
        host = parts.hostname.encode("idna").decode("ascii").lower()
    except (UnicodeError, ValueError):
        return RedactedText("[URL OMITTED]", 0)
    usual = port is None or port == {"http": 80, "https": 443}[scheme]
    site = urlunsplit((scheme, host if usual else f"{host}:{port}", "", "", ""))
    return redact_text(site, max_chars=300)


def without_invisible(value: str) -> str:
    """The text as it looks. Lines and tabs stay, other controls become a space."""

    text = INVISIBLE.sub("", unicodedata.normalize("NFKC", value or ""))
    return "".join(
        char if char in "\n\t" or not unicodedata.category(char).startswith("C") else " "
        for char in text
    )


def _short_paths(text: str) -> str:
    text = _POSIX_PATH.sub(lambda found: f"…/{_last_part(found[0])}", text)
    return _WINDOWS_PATH.sub(lambda found: f"…\\{PureWindowsPath(found[0]).name}", text)


def _last_part(path: str) -> str:
    return path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]


def _is_only_talk(name: str, between: str, word: str) -> bool:
    """``Unexpected token 'function'`` is about a language, and nobody's secret. Without a sign
    between the two, only a word with a digit in it is taken for one."""

    if between.strip() or name.lower() == "bearer":
        return False
    return not any(char.isdigit() for char in word)


def _is_random(word: str) -> bool:
    kinds = (str.islower, str.isupper, str.isdigit, lambda char: not char.isalnum())
    if sum(any(kind(char) for char in word) for kind in kinds) < 3:
        return False
    shares = [count / len(word) for count in Counter(word).values()]
    return -sum(share * math.log2(share) for share in shares) >= _DISORDER


__all__ = [
    "INVISIBLE", "RedactedText", "minimise_file_path", "minimise_url", "redact_text",
    "without_invisible",
]  # fmt: skip
