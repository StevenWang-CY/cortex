"""Takes out of a text what must not leave this Mac.

Paths are cut down to their last part, and an address loses what stands behind its question mark.
Characters that cannot be seen go, and whatever looks like a secret, or stands where one belongs, is
replaced by a word that says what was there. Not every secret looks like one, so this is no promise,
and nobody is told that it is one. Rather a word too many is taken out than one too few.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import PureWindowsPath
from typing import Final

INVISIBLE: Final = re.compile(
    "[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e"
    "\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufff8\U0001bca0-\U0001bca3"
    "\U0001d173-\U0001d17a\U000e0000-\U000e0fff]"
)
"""Those that Unicode itself calls ignorable (``Default_Ignorable_Code_Point``): they are not
drawn, and some of them turn the order of others around."""

_POSIX_PATH: Final = re.compile(
    r"(?:\bfile:(?://)?|(?<![\w:/.]))/(?:[^\s:'\"<>|/]+/)+[^\s:'\"<>|/]+"
)
"""At least two parts, from the root. What stands before it tells a path from the end of an
address: there it is a letter, a colon or another slash."""
_WINDOWS_PATH: Final = re.compile(r"(?i)(?<![\w])(?:[a-z]:\\|\\\\)[^\s:'\"<>|]+")
_QUERY: Final = re.compile(r"(?i)(\bhttps?://[^\s?\"'`<>]+\?)[^\s\"'`<>]+")
"""What is asked of a site can be anything, a key among it."""
_NAME_AND_PASSWORD: Final = re.compile(
    r"(?<![a-z0-9+.-])(?P<scheme>[a-z][a-z0-9+.-]*://)[^/@\s:]*:[^/@\s]+@", re.IGNORECASE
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
    ("SLACK_TOKEN", re.compile(r"\b(?:xox[a-z]|xapp)-[A-Za-z0-9-]{10,}\b")),
    ("WEBHOOK", re.compile(r"\bhooks\.slack\.com/[\w/+-]{10,}")),
    ("ANTHROPIC_KEY", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b")),
    ("API_KEY", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("GOOGLE_KEY", re.compile(r"\bAIza[A-Za-z0-9_-]{30,}")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
    # As curl is given it. A number and a number are a user and a group.
    ("LOGIN", re.compile(r"(?<!\S)(?:-u|--user)[ =][\"']?(?!\d+:\d+\b)[^\s:\"']+:[^\s\"']+")),
)
_NAMED_SECRET: Final = re.compile(
    r"""
    (?<![\w-])
    (?P<loud> (?-i: (?= [A-Z0-9_]+ (?: = | :[ ]+\S+[ ]*(?:\#.*)?$ ) ) ) )?
    (?P<name>
        [\w-]*(?:passw(?:or)?d|passphrase|secret|token|(?:api|access|account|private)[_-]?key)
        (?:[_-][\w-]*+)?+
        | (?:[\w-]*_)?(?:auth(?:orization)?|bearer|pass|pwd)
    )
    (?:
        (?P<sign>
            \s*:[^\n:="'`]{1,40}=\s*(?=["'`])
            | ["'`]?[ \t]*(?:=>(?=\s*["'`])|:=|[=:])(?:\s*(?=["'`])|[ \t]*)
              (?:(?:basic|bearer|digest|token)[ \t]+)?
        )
        (?P<given>
            "[^"\n]+" | '[^'\n]+' | `[^`\n]+`
            | (?(loud) [^\s"'`]+ | ["'`]?[^\s"'`]{7,}[^\s"'`,;] )
        )
        | \s+
        (?P<said>
            "[^"\n]{8,}" | '[^'\n]{8,}' | `[^`\n]{8,}` | ["'`]?[^\s"'`]{7,}[^\s"'`,;]
        )
    )
    """,
    re.IGNORECASE | re.MULTILINE | re.VERBOSE,
)
"""What stands behind such a name: ``given`` to it with a sign, as in a ``.env``, in a program
(there may be a type between the two), in YAML or in JSON, or ``said`` behind a word such as
"password" in a sentence. In quotes, or behind a name that is ``loud`` like those of an
environment, it may be as short as people make them. Elsewhere a short word is about something
else."""
_A_PASSWORD: Final = (
    "passwort|kennwort|contraseñ?n?a|mot de passe|mdp|senha|wachtwoord|lösenord|hasło|parola"
    "|пароль|şifre|mật khẩu|كلمة (?:المرور|السر)|סיסמה|पासवर्ड|รหัสผ่าน|密码|密碼|口令|パスワード|暗証番号|비밀번호|암호"
)
_A_KEY: Final = (
    "schlüssel|clave|clé|chave|chiave|sleutel|ключ|токен|jeton|密钥|密鑰|秘钥|私钥|金鑰|令牌|秘密鍵"
    "|apiキー|トークン|비밀키|토큰"
)
_NAMED_ELSEWHERE: Final = re.compile(
    rf"(?P<named>(?:{_A_PASSWORD}|(?P<key>{_A_KEY}))[\w-]*[\"'`]?[ \t]*(?:=>|:=|[=:])[ \t]*)"
    r"(?P<given>\"[^\"\n]+\"|'[^'\n]+'|`[^`\n]+`|[^\s\"'`]{7,}[^\s\"'`,;])",
    re.IGNORECASE,
)
"""The same in other languages, where it is given to its name with a sign. A key can be one of a
dictionary, so there it counts only if it is long and has a number in it."""
_A_CODE: Final = re.compile(
    r"\b(?:(?:verification|security|confirmation|login|sign-?in|access|one-?time|auth\w*) code|otp|pin"
    r"|passcode|bestätigungscode|sicherheitscode|code de vérification|código de verificación)\b"
    r"[^\d\n]{0,12}(?P<latin>\d{4,8})\b"
    r"|(?:验证码|驗證碼|校验码|動態碼|认证码|認証コード|確認コード|인증번호)[^\d\n]{0,8}(?P<other>\d{4,8})(?!\d)",
    re.IGNORECASE,
)
"""Good for a few minutes, and enough to get in somewhere. An error has a code as well, which is
nobody's secret."""
_HEX: Final = re.compile(r"(?i)(?<=[\"'`])[0-9a-f]{32,}(?=[\"'`])")
_CARD: Final = re.compile(r"(?<![\w.-])[2-6]\d{3}(?:[ -]?\d{4}){2}[ -]?\d{1,7}(?![\w.-])")
"""Most have sixteen digits, in fours. Whether it can be one shows in the last of them."""
_ONLY_TALK: Final = frozenset(
    "argument authentication attribute confirmation encryption incorrect management mismatch"
    " parameter property protected protection provided required strength validation variable"
    " verification".split()
)
"""What programs say about a password, without saying it."""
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
    text = _QUERY.sub(r"\1…", text)
    for label, pattern in (*_SECRETS, ("HEX", _HEX)):
        # Whoever counts the lines finds each where it was.
        text, count = pattern.subn(lambda match: _in_place_of(match[0], label), text)  # noqa: B023
        found += count

    def after_its_name(match: re.Match[str]) -> str:
        nonlocal found
        name, sign, given, said = match.group("name", "sign", "given", "said")
        harmless = _is_only_code(name, sign, given) if given else _is_only_talk(name, said)
        if harmless or "[REDACTED:" in match[0]:
            return match[0]
        found += 1
        return f"{match[0].removesuffix(given or said)}[REDACTED:SECRET]"

    def elsewhere(match: re.Match[str]) -> str:
        nonlocal found
        given = match["given"]
        of_a_dictionary = match["key"] and (len(given) < 8 or not any(map(str.isdigit, given)))
        if of_a_dictionary or "[REDACTED:" in given:
            return match[0]
        found += 1
        return f"{match['named']}[REDACTED:SECRET]"

    def a_code(match: re.Match[str]) -> str:
        nonlocal found
        found += 1
        return match[0].replace(match["latin"] or match["other"], "[REDACTED:CODE]")

    def a_card(match: re.Match[str]) -> str:
        nonlocal found
        if not _can_be_a_card(match[0]):
            return match[0]
        found += 1
        return "[REDACTED:CARD]"

    def drawn_by_lot(match: re.Match[str]) -> str:
        nonlocal found
        if not _is_random(match[0]):
            return match[0]
        found += 1
        return "[REDACTED:HIGH_ENTROPY]"

    for pattern, seen in (
        (_NAMED_SECRET, after_its_name), (_NAMED_ELSEWHERE, elsewhere), (_A_CODE, a_code),
        (_CARD, a_card), (_LONG_WORD, drawn_by_lot),
    ):  # fmt: skip
        text = pattern.sub(seen, text)
    return RedactedText(text[:max_chars], found)


def _in_place_of(secret: str, label: str) -> str:
    return f"[REDACTED:{label}]" + "\n" * secret.count("\n")


def _can_be_a_card(number: str) -> bool:
    """By the digit that every card has at its end to find a mistake (Luhn, 1960)."""

    digits = [int(char) for char in reversed(number) if char.isdigit()]
    doubled = [sum(divmod(2 * digit, 10)) for digit in digits[1::2]]
    return 13 <= len(digits) <= 19 and (sum(digits[::2]) + sum(doubled)) % 10 == 0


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


def _is_only_talk(name: str, word: str) -> bool:
    """``Unexpected token 'function'`` is about a language, and nobody's secret. There the word
    has to have a digit in it to be taken for one."""

    if name.lower() in {"pass", "pwd"}:
        return True
    if name.lower() in {"token", "auth", "authorization"}:
        return not any(char.isdigit() for char in word)
    return word.strip("\"'`.,:;!?()").lower() in _ONLY_TALK


def _is_only_code(name: str, sign: str, word: str) -> bool:
    """``nextToken = read()``. In a program that writes its names like this, a secret stands in
    quotes."""

    in_quotes = word[0] in "\"'`"
    return sign in {" = ", " := "} and not in_quotes and bool(re.search("[a-z][A-Z]", name))


def _is_random(word: str) -> bool:
    kinds = (str.islower, str.isupper, str.isdigit, lambda char: not char.isalnum())
    if sum(any(kind(char) for char in word) for kind in kinds) < 3:
        return False
    shares = [count / len(word) for count in Counter(word).values()]
    return -sum(share * math.log2(share) for share in shares) >= _DISORDER


__all__ = ["INVISIBLE", "RedactedText", "redact_text", "without_invisible"]
