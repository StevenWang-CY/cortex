"""The key of this Mac: a random number in a file that only its owner can read.

Any page in a browser can speak to the ports of the Mac it is shown on, and so can any
extension. None of them can read this file. So whoever wants something from Cortex has to know what
is in it: the app, an editor, and the extension of the browser, which cannot read files either and
is handed the key by :mod:`cortex.scripts.native_host`. How they show that they know it, and do not
say it to somebody else, is in :mod:`~cortex.libs.auth.greeting`.

The first start makes the key, and it stays the same until the person wants another one. It is no
protection from a program that runs as this person: that one can read whatever they can.
"""

from __future__ import annotations

import logging
import os
import secrets
import sys
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

AUTH_TOKEN_FILENAME = "key"
"""Not ``auth.token``, as up to version 0.6. The extensions of those versions showed their key to
whoever listened in the place of Cortex. A stranger may know it, so it is never taken up."""
_TOKEN_BYTES = 32

_TokenSignature = tuple[int, int, int]
"""The number of a file, when it was written, and its size."""
_token_cache: dict[str, tuple[_TokenSignature, str | None]] = {}
"""What was read last, by its path. The key is compared with every request, so the file is only read
again if it is another one. A new key is a new file, and counts from the next request on."""
_token_cache_lock = threading.Lock()


def _invalidate_token_cache(target: Path) -> None:
    with _token_cache_lock:
        _token_cache.pop(str(target), None)


def _write_token_file(target: Path, token: str) -> None:
    """Write it into a new file, and put that in the place of the old one.

    Nobody else can read it at any moment: it is made with these rights and does not get them
    later. Each has a name of its own, so what a crash has left is in nobody's way, and none is
    written through a link that somebody has laid there.
    """

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{secrets.token_hex(4)}.tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    flags |= getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(tmp, flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(token + "\n")
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:
                pass
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            # Not every disk knows such rights, and on Windows only the owner can read it anyway.
            if sys.platform not in ("win32", "cygwin"):
                logger.warning("Could not set 0600 on %s", tmp)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    finally:
        _invalidate_token_cache(target)


def auth_token_path() -> Path:
    """Where it is: with the other small files of Cortex."""

    from cortex.libs.utils.platform import get_config_dir

    return get_config_dir() / AUTH_TOKEN_FILENAME


def load_or_create_token(path: Path | None = None) -> str:
    """The key, and a new one if there is none, or none that anybody could believe."""

    target = path or auth_token_path()
    target.parent.mkdir(parents=True, exist_ok=True)

    existing = load_token_or_none(target)
    if existing is not None:
        return existing
    if target.exists():
        logger.warning(
            "Auth token at %s was empty, too short or unreadable; regenerating", target
        )

    token = secrets.token_hex(_TOKEN_BYTES)
    _write_token_file(target, token)
    logger.info("Generated new Cortex auth token at %s", target)
    return token


def rotate_token(path: Path | None = None) -> str:
    """Make another key. From now on the old one opens nothing, and whoever knows only that has to
    read the file again."""

    target = path or auth_token_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(_TOKEN_BYTES)
    _write_token_file(target, token)
    logger.info("Rotated Cortex auth token at %s", target)
    return token


def load_token_or_none(path: Path | None = None) -> str | None:
    """The key if there is one. Asking for it makes none: only the start of Cortex does that, and
    whoever knocks at the door does not decide when there is a key."""

    target = path or auth_token_path()
    key = str(target)
    try:
        st = target.stat()
    except FileNotFoundError:
        _invalidate_token_cache(target)
        return None
    except OSError:
        return None
    signature: _TokenSignature = (int(st.st_ino), int(st.st_mtime_ns), int(st.st_size))
    with _token_cache_lock:
        cached = _token_cache.get(key)
    if cached is not None and cached[0] == signature:
        return cached[1]
    try:
        existing = target.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    value: str | None = existing if existing and len(existing) >= 32 else None
    with _token_cache_lock:
        _token_cache[key] = (signature, value)
    return value


_DUMMY_TOKEN = "0" * (_TOKEN_BYTES * 2)


def verify_token(presented: str | None, *, path: Path | None = None) -> bool:
    """Whether this is the key. It never raises.

    A comparison is made in any case, also if nothing was shown or there is no key at all. It
    takes the same time then, and that time tells nobody which of these it was.
    """

    if not presented:
        secrets.compare_digest(_DUMMY_TOKEN, _DUMMY_TOKEN)
        return False
    stored = load_token_or_none(path)
    if stored is None:
        secrets.compare_digest(_DUMMY_TOKEN, presented.strip())
        return False
    try:
        return secrets.compare_digest(stored.strip(), presented.strip())
    except Exception:
        return False
