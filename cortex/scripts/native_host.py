#!/usr/bin/env python3
"""What a browser starts to reach Cortex when the extension cannot do so by itself.

The extension can neither start a program nor read a file. So Chrome or Edge starts this one
for a single question, writes the question to its input and reads the answer from its output:
four bytes with the length, least first, and then JSON. It starts Cortex, stops it, says
whether it runs, brings its window to the front, and hands over the key of this Mac. The
browser itself has checked that it is the extension that asks.

Nothing but an answer may be written to the output. What there is to say otherwise goes into
``~/Library/Logs/Cortex/native-host.log``.
"""

from __future__ import annotations

import json
import os
import shlex
import socket
import struct
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import TYPE_CHECKING

from cortex.libs.config.ports import WEBSOCKET_PORT
from cortex.libs.utils.daemon_process import APP, DaemonProcess

if TYPE_CHECKING:
    from cortex.libs.schemas.native_messaging import NativeMessage

Answer = dict[str, object]

LOG = Path.home() / "Library" / "Logs" / "Cortex" / "native-host.log"
_LOG_BYTES = 512 * 1024
_OLDER_LOGS = 2
BUNDLE = "com.cortex.daemon"
"""How macOS knows ``Cortex.app``, wherever the person has put it."""
LONGEST = 64 * 1024
"""Bytes. A question has less than a hundred."""
APP_BEGINS_WITHIN, CHECKOUT_BEGINS_WITHIN = 20.0, 12.0
"""Seconds. An app has to be opened by macOS first, and may have to ask the person something."""
_NOT_INSTALLED = (
    "Cortex.app is not installed in /Applications. Move Cortex.app into /Applications (or"
    " reinstall from the DMG) and try again."
)


def log(text: str) -> None:
    """Write a line down. The file is renewed when it is full, because a host that fails is
    started again and again. Whether this works is no reason not to answer."""

    try:
        LOG.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if LOG.exists() and LOG.stat().st_size >= _LOG_BYTES:
            for age in range(_OLDER_LOGS, 0, -1):
                younger = LOG if age == 1 else LOG.with_name(f"{LOG.name}.{age - 1}")
                if younger.exists():
                    younger.replace(LOG.with_name(f"{LOG.name}.{age}"))
        with LOG.open("a", encoding="utf-8") as file:
            file.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {text}\n")
        LOG.chmod(0o600)
    except OSError:
        pass


# -- the question and the answer --------------------------------------------


def read_question() -> bytes | None:
    """What the browser has written, or ``None`` if it has written nothing. What follows a
    length that makes no sense is not read: the browser may never end it."""

    length = sys.stdin.buffer.read(4)
    if not length:
        return None
    if len(length) < 4:
        raise ValueError("native_message_truncated_header")
    (size,) = struct.unpack("<I", length)
    if size > LONGEST:
        raise ValueError("native_message_too_large")
    question = sys.stdin.buffer.read(size)
    if len(question) != size:
        raise ValueError("native_message_truncated_payload")
    return question


def write_answer(answer: Answer) -> None:
    written = json.dumps(answer).encode("utf-8")
    sys.stdout.buffer.write(struct.pack("<I", len(written)) + written)
    sys.stdout.buffer.flush()


def send(answer: Answer) -> None:
    """Write it, if the extension will understand it."""

    from cortex.libs.schemas.native_messaging import validate_native_response

    write_answer(validate_native_response(answer).model_dump(mode="json", exclude_none=True))


def failure(why: object, *, of: str | None = None, detail: object | None = None) -> Answer:
    answer: Answer = {
        "command": "error", "status": "error", "error": str(why)[:4096] or "unknown_error",
    }  # fmt: skip
    if of:
        answer["request_command"] = of[:64]
    if detail is not None:
        answer["detail"] = str(detail)[:8192]
    return answer


# -- starting it, and stopping it -------------------------------------------


def is_running() -> bool:
    """Programs can connect to it."""

    try:
        with socket.create_connection(("127.0.0.1", WEBSOCKET_PORT), timeout=1):
            return True
    except OSError:
        return False


def is_installed() -> bool:
    return os.path.isdir(APP)


def is_packaged() -> bool:
    """This is ``CortexNativeHost`` from inside the app."""

    return bool(getattr(sys, "frozen", False))


def launch() -> Answer:
    """Start Cortex as its own program, and wait until it can be reached.

    It must not belong to the browser: macOS asks a program for the permissions of whoever has
    started it, and a browser may not use the camera. So LaunchServices opens the app, and a
    checkout is started in Terminal, which has permissions of its own.
    """

    if is_running():
        return {"status": "already_running"}
    if is_installed():
        why = _start("open", APP)
        within = APP_BEGINS_WITHIN
    elif is_packaged():
        why = _start("open", "-b", BUNDLE) and _NOT_INSTALLED
        within = APP_BEGINS_WITHIN
    else:
        why = _start("osascript", "-e", f'tell application "Terminal" to do script "{_checkout()}"')
        within = CHECKOUT_BEGINS_WITHIN
    if why:
        return {"status": "error", "error": why}
    until = time.monotonic() + within
    while time.monotonic() < until:
        time.sleep(0.5)
        if is_running():
            return {"status": "launched"}
    return {"status": "timeout", "error": f"Nobody can connect to port {WEBSOCKET_PORT} yet"}


def _start(*command: str) -> str:
    """Run it. Says why it failed, or nothing."""

    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError) as error:
        log(f"{command[0]} failed: {error}")
        return str(error)
    if done.returncode:
        log(f"{command[0]} failed with {done.returncode}: {done.stderr.strip()}")
        return done.stderr.strip() or f"{command[0]} failed"
    return ""


def _checkout() -> str:
    """What a developer would type into Terminal. This file may be a copy elsewhere, so the
    checkout is where the package is."""

    import cortex

    root = Path(cortex.__file__).resolve().parents[1]
    python = os.path.abspath(sys.executable)
    return (
        f"cd {shlex.quote(str(root))} && {shlex.quote(python)} -m cortex.apps.desktop_shell.main"
        f" 2>&1 | tee -a {shlex.quote(str(root / 'cortex_daemon.log'))}"
    )


def stop() -> Answer:
    """Stop Cortex. It is only said to have stopped if that is so."""

    came_of_it = DaemonProcess().stop(_key_if_there(), log)
    log(f"Stopping: {came_of_it}")
    if came_of_it.outcome == "failed":
        return {"status": "error", "error": came_of_it.why}
    return {"status": "stopped"}


# -- the rest ----------------------------------------------------------------


def hand_over_the_key() -> Answer:
    """The key is in a file that only this person can read, and so can this program."""

    from cortex.libs.auth import load_or_create_token

    return {"command": "get_auth_token", "status": "ok", "auth_token": load_or_create_token()}


def _key_if_there() -> str:
    """Whoever talks to the daemon needs its key. If there is none, it has never run."""

    from cortex.libs.auth.local_token import load_token_or_none

    return load_token_or_none() or ""


def raise_window(target: str) -> Answer:
    """Have the desktop app come to the front.

    If Cortex lets nobody in who comes from here, macOS brings it forward. That is when somebody
    needs it most: it can say what is wrong.
    """

    body = json.dumps({"target": target}).encode("utf-8")
    code, said = DaemonProcess().answer("POST", "/dashboard/raise", _key_if_there(), body)
    if code is None:
        why = "Cortex is not running"
    elif code in (401, 403):
        why = _start("open", APP)
    elif not 200 <= code < 300:
        why = f"Cortex answered {code}"
    else:
        why = "" if _has_raised(said) else "Cortex has no window that could come to the front"
        if not why and is_packaged():
            # Its window is there now, but behind the browser: macOS lets a program come forward
            # that somebody opens, and not one that wants to.
            _start("open", APP)
    if why:
        return failure(why, of="raise_dashboard")
    return {"command": "raise_dashboard", "status": "ok", "http_status": code}


def _has_raised(said: bytes) -> bool:
    try:
        answer = json.loads(said)
    except ValueError:
        return False
    return isinstance(answer, dict) and answer.get("raised") is True


def answer_to(message: NativeMessage) -> Answer:
    match message.command:
        case "launch":
            return {"command": "launch", **launch()}
        case "stop":
            return {"command": "stop", **stop()}
        case "status":
            return {"command": "status", "status": "running" if is_running() else "stopped"}
        case "get_auth_token":
            return hand_over_the_key()
        case "raise_dashboard":
            return raise_window(message.target)


def main() -> None:
    """Answer one question. There is always an answer, because the extension waits for one."""

    try:
        question = read_question()
        if question is None:
            log("Nobody has asked anything")
            return
        from cortex.libs.schemas.native_messaging import NotUnderstood, read_native_message

        try:
            message = read_native_message(question)
        except NotUnderstood as error:
            log(f"Nobody understands that: {error.detail}")
            send(failure(error.why, detail=error.detail))
            return
        answer = answer_to(message)
        # Not the whole answer: the key may be in it.
        log(f"{message.command}: {answer.get('status')}")
        send(answer)
    except Exception as error:
        log(f"It has failed: {traceback.format_exc()}")
        try:
            send(failure(error))
        except Exception:
            # Not even the form of an answer is known. This one says nothing of this Mac.
            write_answer(failure("native_host_initialization_failed"))


if __name__ == "__main__":
    main()
