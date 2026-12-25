"""What is asked of Cortex over HTTP: a copy of everything, erasing it, another key, and what is
pressed about the Macs. No Qt.

It takes longer than a letter may, and each of these waits for the answer: it is something for
``Errands``. If it went wrong it raises ``Refused``, and :func:`why` says it to the person.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from http import HTTPStatus
from pathlib import Path
from typing import Any, Final, Literal

from cortex.apps.desktop_shell.mistakes import note
from cortex.apps.desktop_shell.views.days import export
from cortex.apps.desktop_shell.views.settings import linking
from cortex.libs.auth import calling, load_token_or_none
from cortex.libs.config.ports import HERE
from cortex.libs.config.settings import CortexConfig
from cortex.libs.schemas.storage import StorageCopyResponse, StorageDeleteResponse
from cortex.libs.utils.daemon_process import DaemonProcess
from cortex.services.presentation.words import sentence

logger = logging.getLogger(__name__)

_WITHIN: Final = 55.0
"""Seconds. The page gives up after a minute."""
_AT_ONCE: Final = 3.0
"""The same for a question that is answered from memory, while somebody looks at it."""
_LOG: Final = "Its log says what happened."
_NOT_RUNNING: Final = "Cortex isn’t running on this Mac."
_NO_ANSWER: Final = "Cortex didn’t answer. Try again in a moment."
_TOO_OFTEN: Final = "That was too often. Try again in a minute."


class Refused(Exception):
    """Why not, in Cortex's own words. ``known``: it is the Cortex of this account that has said so."""

    def __init__(self, why: str, *, known: bool = True) -> None:
        super().__init__(why)
        self.known = known


def save_copy(config: CortexConfig, file: str) -> None:
    """Everything Cortex has kept, in this file."""

    made = StorageCopyResponse.model_validate(_ask(config, "/storage/copy"))
    copy = Path(config.storage.path).expanduser() / "exports" / made.filename
    try:
        export.put(Path(file), copy.read_bytes())
    except OSError as error:
        logger.error("A copy of everything could not be written: %s", type(error).__name__)
        raise Refused(export.why_not(error)) from error
    finally:
        copy.unlink(missing_ok=True)


def erase_everything(config: CortexConfig, *, everywhere: bool = False) -> tuple[str, ...]:
    """Here, in the browser and in the editor, or on every linked Mac. Says what may be left, in
    sentences."""

    asked = {"scopes": ["all"], "confirmation": "DELETE CORTEX DATA", "everywhere": everywhere}
    return StorageDeleteResponse.model_validate(_ask(config, "/storage/delete", asked)).may_stay


def erase_a_day(config: CortexConfig, day: str) -> tuple[str, ...]:
    """The same for the day of this date, and on every Mac that is linked."""

    asked = {"day": day, "confirmation": "DELETE CORTEX DATA"}
    return StorageDeleteResponse.model_validate(_ask(config, "/storage/delete/day", asked)).may_stay


def make_another_key(config: CortexConfig) -> None:
    """Whoever has the old one can do nothing with it any more. Browser and editor get the new
    one by themselves."""

    _ask(config, "/key/another")


def press_about_macs(config: CortexConfig, press: linking.MacsPress) -> None:
    """Something on the page "Your Macs". What comes of it is in the next ``MacsView``."""

    where, what = _about_macs(press)
    _ask(config, f"/link/{where}", what)


def _about_macs(press: linking.MacsPress) -> tuple[str, Mapping[str, object] | None]:
    match press:
        case linking.ShowCode(relay, key):
            return "code", {name: said for name, said in (("relay", relay), ("door_key", key)) if said}
        case linking.HideCode():
            return "code/hide", None
        case linking.LetIn(yes):
            return "answer", {"yes": yes}
        case linking.UseCode(relay, code):
            return "join", {"relay": relay, "code": code}
        case linking.StopWaiting():
            return "join/stop", None
        case linking.Rename(label):
            return "name", {"label": label}
        case linking.Unlink(mac):
            return "unlink", {"mac": mac}
        case linking.Leave():
            return "leave", None
        case linking.Share(what, on):
            return "share", {"what": what, "on": on}
        case linking.SpeakApart(on):
            return "apart", {"on": on}
        case linking.GiveKey(key):
            return "door", {"door_key": key}
        case linking.Help():
            return "retry", None


WhyNot = Literal["", "no window", "other account", "no answer", "older"]


def show_the_window(config: CortexConfig) -> WhyNot:
    """Of the Cortex that runs already. Says why not, if it has not come."""

    try:
        raised = _ask(config, "/dashboard/raise", within=_AT_ONCE)["raised"]
    except Refused as error:
        port = config.api.port
        if not (error.known or DaemonProcess().is_ours(port)):
            return "other account"
        # Whoever has opened that one has its key in their home. If it lets nobody in all the same,
        # it is one from before the update that still runs.
        older = not error.known and calling.is_older(HERE, port, within=_AT_ONCE)
        return "older" if older else "no answer"
    return "" if raised else "no window"


def end_the_other(config: CortexConfig) -> None:
    """The one of this account that runs already, so that the one in this program can begin. This comes
    back once it is gone, or if it cannot be ended."""

    DaemonProcess().end_who_has((config.api.port, config.api.ws_port), logger.info)


def why(error: Exception) -> str:
    """What to say to the person about an errand that has failed."""

    if isinstance(error, Refused):
        return sentence(str(error))
    note("an errand", error)
    return f"Something went wrong here. {_LOG}"


def _ask(config: CortexConfig, path: str, what: object = None, *, within: float = _WITHIN) -> Any:
    """Only the Cortex of this account gets to see the key, and what is asked. It need not be the
    one in this program, which does not begin if somebody else has its ports."""

    key, body = load_token_or_none(), None if what is None else json.dumps(what).encode()
    try:
        if key is None:
            raise calling.NotCortex("Cortex has never run here, or it would have left a key")
        code, said = calling.ask(
            HERE, config.api.port, "POST", path, key=key, body=body, within=within
        )
        if code < HTTPStatus.BAD_REQUEST:
            return json.loads(said)
    except (OSError, ValueError) as error:
        logger.error("Cortex has not answered %s: %s", path, type(error).__name__)
        stranger = isinstance(error, calling.NotCortex)
        nobody = stranger or isinstance(error, ConnectionRefusedError)
        raise Refused(_NOT_RUNNING if nobody else _NO_ANSWER, known=not stranger) from error
    logger.error("Cortex has refused %s: %d", path.partition("?")[0], code)
    raise _refused(code, said)


def _refused(code: int, said: bytes) -> Refused:
    """With its reason, if it has given one."""

    if code == HTTPStatus.TOO_MANY_REQUESTS:
        return Refused(_TOO_OFTEN)
    try:
        reason = json.loads(said)["detail"]
    except (ValueError, KeyError, TypeError):
        reason = None
    return Refused(
        reason if isinstance(reason, str) and reason else _LOG,
        known=code not in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN),
    )


__all__ = [
    "Refused", "WhyNot", "end_the_other", "erase_a_day", "erase_everything", "make_another_key",
    "press_about_macs", "save_copy", "show_the_window", "why",
]
