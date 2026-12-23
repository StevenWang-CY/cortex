"""Keys, sealing and signing.

The relay carries everything and may be run by anyone, so it is treated as
curious and careless: it can read what is not sealed, and it can drop, repeat,
reorder or invent messages. What it must never be able to do is learn what a
person is working on, or make one Mac believe another said something.

Only primitives from the ``cryptography`` package are used, each for the job
it was made for:

*   Ed25519 says *which* Mac wrote something. Every Mac holds the shared key,
    so the seal alone could not tell them apart.
*   ChaCha20-Poly1305 keeps contents private and binds them to their header.
    Every Mac seals under its own key derived with HKDF-SHA256, with a random
    nonce. A counter would be shorter, but a Mac restored from a backup would
    repeat it.
*   X25519 hands a new shared key to the Macs that stay when one is unlinked.
*   scrypt stretches the code a person copies from one screen to the other.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import zlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from cortex.link.wire import is_id

_LABEL = b"cortex-link/v1/"
_NONCE = 12
_KEY = 32
_TAG = 16
HANDED_BYTES = _KEY + _NONCE + _KEY + _TAG
"""The size of a shared key sealed for one Mac: a fresh public key, a nonce, the
key itself and the tag that proves nobody touched it."""
_SMALLEST_PAD = 256
_LARGEST_PAD = 512 * 1024
MAX_SEALED_BYTES = _NONCE + _LARGEST_PAD + _TAG
"""The largest seal there is. A relay takes this much, and not a byte more."""
_MAX_OPENED_BYTES = 8 * 1024 * 1024

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTVWXYZ0123456789"
"""Crockford's base 32 without look-alikes; I, L, O and U are accepted for 1, 1, 0, V."""
CODE_LETTERS = 16
_LOOK_ALIKES = str.maketrans({"I": "1", "L": "1", "O": "0", "U": "V"})


class SealBroken(ValueError):
    """The contents are not what their author sealed. Trust nothing in them."""


def canonical(value: object) -> bytes:
    """The one byte form of a JSON value, for hashing, sealing and signing."""

    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode()


def encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def decode(text: object) -> bytes:
    """Read what :func:`encode` wrote, and nothing else.

    Base64 can spell the same bytes in several ways, and which of them a library
    reads changes even between versions of one language.
    """

    if not isinstance(text, str):
        raise SealBroken("expected text")
    try:
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except ValueError as error:
        raise SealBroken("not base64") from error
    if encode(raw) != text:
        raise SealBroken("not base64")
    return raw


def new_id() -> str:
    """A name nobody else will pick: 128 random bits."""

    return secrets.token_hex(16)


def new_key() -> bytes:
    return secrets.token_bytes(_KEY)


def _derive(secret: bytes, purpose: str, *, salt: bytes | None = None) -> bytes:
    return HKDF(algorithm=SHA256(), length=32, salt=salt, info=_LABEL + purpose.encode()).derive(
        secret
    )


# -- sealing ----------------------------------------------------------------


def seal(key: bytes, contents: Mapping[str, Any], bound_to: bytes) -> bytes:
    """Seal ``contents`` so that they open only together with ``bound_to``.

    Contents are compressed, then padded to the next power of two, so their
    length gives away little beyond "small", "medium" or "large".
    """

    plain = zlib.compress(canonical(contents), 6)
    size = _SMALLEST_PAD
    while size < len(plain) + 4:
        size *= 2
    if size > _LARGEST_PAD:
        raise ValueError("too much to seal at once")
    padded = len(plain).to_bytes(4, "big") + plain + bytes(size - 4 - len(plain))
    nonce = os.urandom(_NONCE)
    return nonce + ChaCha20Poly1305(key).encrypt(nonce, padded, _LABEL + bound_to)


def unseal(key: bytes, sealed: bytes, bound_to: bytes) -> dict[str, Any]:
    if len(sealed) <= _NONCE:
        raise SealBroken("too short")
    try:
        padded = ChaCha20Poly1305(key).decrypt(
            sealed[:_NONCE], sealed[_NONCE:], _LABEL + bound_to
        )
    except InvalidTag as error:
        raise SealBroken("wrong key or altered contents") from error
    size = int.from_bytes(padded[:4], "big")
    if size > len(padded) - 4:
        raise SealBroken("impossible length")
    opener = zlib.decompressobj()
    try:
        plain = opener.decompress(padded[4 : 4 + size], _MAX_OPENED_BYTES)
    except zlib.error as error:
        raise SealBroken("unreadable contents") from error
    if opener.unconsumed_tail or not opener.eof:
        raise SealBroken("cut short, or too large once opened")
    try:
        contents = json.loads(plain)
    except ValueError as error:
        raise SealBroken("unreadable contents") from error
    if not isinstance(contents, dict):
        raise SealBroken("expected an object")
    return contents


# -- one Mac's own keys -----------------------------------------------------


@dataclass(frozen=True, slots=True)
class Identity:
    """The secret half of a Mac. It never leaves the Mac or its Keychain."""

    mac: str
    signing: bytes = field(repr=False)
    agreeing: bytes = field(repr=False)

    @classmethod
    def create(cls) -> Identity:
        return cls(
            new_id(),
            Ed25519PrivateKey.generate().private_bytes_raw(),
            X25519PrivateKey.generate().private_bytes_raw(),
        )

    def card(self) -> Card:
        return Card(
            self.mac,
            Ed25519PrivateKey.from_private_bytes(self.signing).public_key().public_bytes_raw(),
            X25519PrivateKey.from_private_bytes(self.agreeing).public_key().public_bytes_raw(),
        )

    def sign(self, purpose: str, content: bytes) -> bytes:
        key = Ed25519PrivateKey.from_private_bytes(self.signing)
        return key.sign(_to_sign(purpose, content))

    def open_from(self, sealed: bytes, purpose: str) -> bytes:
        """Open something handed to this Mac alone with :meth:`Card.hand_over`."""

        if len(sealed) != HANDED_BYTES:
            raise SealBroken("not a handed key")
        theirs = X25519PublicKey.from_public_bytes(sealed[:32])
        secret = X25519PrivateKey.from_private_bytes(self.agreeing).exchange(theirs)
        key = _derive(secret, f"hand/{purpose}", salt=sealed[:32] + self.card().agreeing)
        try:
            return ChaCha20Poly1305(key).decrypt(sealed[32 : 32 + _NONCE], sealed[32 + _NONCE :], None)
        except InvalidTag as error:
            raise SealBroken("not meant for this Mac") from error

    def to_json(self) -> dict[str, str]:
        return {
            "mac": self.mac,
            "signing": encode(self.signing),
            "agreeing": encode(self.agreeing),
        }

    @classmethod
    def from_json(cls, value: Mapping[str, Any]) -> Identity:
        return cls(str(value["mac"]), decode(value["signing"]), decode(value["agreeing"]))


@dataclass(frozen=True, slots=True)
class Card:
    """The public half: how others recognise this Mac."""

    mac: str
    signing: bytes
    agreeing: bytes

    def verify(self, purpose: str, content: bytes, signature: bytes) -> None:
        try:
            Ed25519PublicKey.from_public_bytes(self.signing).verify(
                signature, _to_sign(purpose, content)
            )
        except InvalidSignature as error:
            raise SealBroken(f"not signed by {self.mac}") from error

    def hand_over(self, secret: bytes, purpose: str) -> bytes:
        """Seal ``secret`` so that only this Mac can open it."""

        fleeting = X25519PrivateKey.generate()
        ours = fleeting.public_key().public_bytes_raw()
        shared = fleeting.exchange(X25519PublicKey.from_public_bytes(self.agreeing))
        key = _derive(shared, f"hand/{purpose}", salt=ours + self.agreeing)
        nonce = os.urandom(_NONCE)
        return ours + nonce + ChaCha20Poly1305(key).encrypt(nonce, secret, None)

    def to_json(self) -> dict[str, str]:
        return {
            "mac": self.mac,
            "signing": encode(self.signing),
            "agreeing": encode(self.agreeing),
        }

    @classmethod
    def from_json(cls, value: Any) -> Card:
        """Read a card that is exactly a card: nothing more in it, nothing odd."""

        try:
            card = cls(value["mac"], decode(value["signing"]), decode(value["agreeing"]))
        except (KeyError, TypeError) as error:
            raise SealBroken("malformed card") from error
        sizes = {len(card.signing), len(card.agreeing)}
        if not is_id(card.mac) or sizes != {_KEY} or card.to_json() != value:
            raise SealBroken("malformed card")
        return card


def _to_sign(purpose: str, content: bytes) -> bytes:
    return _LABEL + b"sign/" + purpose.encode() + b"\0" + hashlib.sha256(content).digest()


# -- the shared key ---------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Keyring:
    """The shared keys, one per epoch. A new epoch begins when a Mac leaves."""

    epochs: Mapping[int, bytes] = field(repr=False)

    @classmethod
    def create(cls) -> Keyring:
        return cls({1: new_key()})

    @property
    def epoch(self) -> int:
        return max(self.epochs)

    def with_epoch(self, epoch: int, key: bytes) -> Keyring:
        if len(key) != _KEY:
            raise SealBroken("malformed key")
        known = self.epochs.get(epoch)
        if known is not None and known != key:
            raise SealBroken("two different keys for one epoch")
        return Keyring({**self.epochs, epoch: key})

    def for_mac(self, epoch: int, mac: str) -> bytes:
        return _derive(self._key(epoch), f"entry/{mac}")

    def for_head(self, epoch: int) -> bytes:
        return _derive(self._key(epoch), "head")

    def label(self, name: str) -> str:
        """An opaque name for the relay to file something under."""

        first = self.epochs[min(self.epochs)]
        return _derive(first, f"label/{name}").hex()[:32]

    def _key(self, epoch: int) -> bytes:
        try:
            return self.epochs[epoch]
        except KeyError as error:
            raise SealBroken(f"no key for epoch {epoch}") from error

    def handed_to(self, card: Card) -> dict[str, str]:
        """All keys, each sealed so that only this Mac can open it."""

        return {
            str(epoch): encode(card.hand_over(key, f"join/{epoch}"))
            for epoch, key in self.epochs.items()
        }

    @classmethod
    def opened_by(cls, reader: Identity, handed: Mapping[str, Any]) -> Keyring:
        return cls(
            {
                int(epoch): reader.open_from(decode(box), f"join/{epoch}")
                for epoch, box in handed.items()
            }
        )

    def to_json(self) -> dict[str, str]:
        return {str(epoch): encode(key) for epoch, key in self.epochs.items()}

    @classmethod
    def from_json(cls, value: Mapping[str, Any]) -> Keyring:
        return cls({int(epoch): decode(key) for epoch, key in value.items()})


# -- the code between two screens -------------------------------------------


@dataclass(frozen=True, slots=True)
class Rendezvous:
    """Where two Macs meet, and the key they meet under.

    Both come from one code. Eighty random bits, stretched, cannot be guessed
    by the relay even from everything it stored, so no further check of the
    other side is needed: whoever knows the code was shown it.
    """

    mailbox: str
    key: bytes = field(repr=False)

    @classmethod
    def from_code(cls, code: str) -> Rendezvous:
        stretched = Scrypt(salt=_LABEL + b"code", length=48, n=2**17, r=8, p=1).derive(
            tidy_code(code).encode()
        )
        return cls(stretched[:16].hex(), stretched[16:])


def new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LETTERS))


def show_code(code: str) -> str:
    """Group a code the way a person reads it aloud."""

    return "-".join(code[start : start + 4] for start in range(0, len(code), 4))


def tidy_code(typed: str) -> str:
    """Accept the code however it was typed or pasted."""

    code = "".join(typed.split()).replace("-", "").upper().translate(_LOOK_ALIKES)
    if len(code) != CODE_LETTERS or any(letter not in CODE_ALPHABET for letter in code):
        raise ValueError(f"a link code has {CODE_LETTERS} letters and digits")
    return code
