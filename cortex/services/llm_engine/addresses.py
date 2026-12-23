"""Which addresses a suggestion may open.

An address that Claude names was not looked up by anybody. So it has to be one of a public page
that somebody can see is one. Everything else is worse than a search.
"""

from __future__ import annotations

import hashlib
import re
from typing import Final
from urllib.parse import SplitResult, urlsplit

_LONGEST: Final = 500
_HOST: Final = re.compile(r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
"""At least two parts, and the last one has only letters. So it is no number in any notation."""
_FOUR_NUMBERS: Final = re.compile(r"(?:^|\.)\d{1,3}(?:\.\d{1,3}){3}(?:\.|$)")
_NOT_PUBLIC: Final = frozenset(
    {
        "alt", "arpa", "corp", "example", "home", "internal", "intranet", "invalid", "lan", "local",
        "localdomain", "localhost", "onion", "private", "test",
    }
)  # fmt: skip
"""How names end that are good only on this Mac, in this house, or nowhere."""
_FOR_EXAMPLES: Final = re.compile(r"(?:^|\.)example\.(?:com|net|org)$")


def public_page(address: str) -> str:
    """The address as it is opened. Raises ``ValueError``, with a word on what is wrong with it.

    What stands behind a question mark is cut off. A page of documentation is found without it,
    and it could carry words to a place without the card showing any of them.
    """

    text = address.strip()
    if len(text) > _LONGEST or not text.isascii() or not text.isprintable() or " " in text:
        raise ValueError("it is not written like an address")
    parts = urlsplit(text)
    _check(parts, text)
    path = parts.path or "/"
    return f"https://{parts.hostname}{path}" + (f"#{parts.fragment}" if parts.fragment else "")


def _check(parts: SplitResult, text: str) -> None:
    host = parts.hostname or ""
    if parts.scheme != "https" or "\\" in text:
        raise ValueError("it is not https")
    if "@" in parts.netloc:
        raise ValueError("there is a name or a password in it")
    if not re.fullmatch(r"[^:]*(?::(?:443)?)?", parts.netloc):
        raise ValueError("it asks for a port")
    if (
        not _HOST.fullmatch(host)
        or _FOUR_NUMBERS.search(host)
        or host.rpartition(".")[2] in _NOT_PUBLIC
        or _FOR_EXAMPLES.search(host)
    ):
        raise ValueError("it is not on the public web")
    if any(part.startswith("xn--") for part in host.split(".")):
        # Such a name shows letters that look like others.
        raise ValueError("its name is written in other letters")


def digests_of(address: str) -> frozenset[str]:
    """What the browser may call this page. It tells only the beginning of a hash of the whole
    address, so the small differences that lead to the same page are tried one by one."""

    page = address.partition("#")[0]
    ways = {address, page, page.rstrip("/"), f"{page.rstrip('/')}/"}
    return frozenset(hashlib.sha256(way.encode()).hexdigest()[:16] for way in ways)


def says_something_else(name: str, address: str) -> bool:
    """Whether the name of a page names something that its address does not have.

    A name with a dot in it is a site, a version or a call. If it is not in the address, either
    the one or the other is wrong, and nobody who sees the card could tell which.
    """

    if "://" in name or "@" in name:
        return True
    has = re.sub(r"[^a-z0-9]", "", address.lower())
    dotted = re.findall(r"\w+(?:\.\w+)+", name.lower())
    return any(re.sub(r"[^a-z0-9]", "", word) not in has for word in dotted)


__all__ = ["digests_of", "public_page", "says_something_else"]
