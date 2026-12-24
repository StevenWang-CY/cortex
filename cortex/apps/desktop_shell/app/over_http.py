"""What is asked of Cortex over HTTP: a copy of everything, erasing it, another key, and what is
pressed about the Macs. No Qt.

It takes longer than a letter may, and each of these waits for the answer: it is something for
``Errands``. If it went wrong it raises ``Refused``, and :func:`why` says it to the person.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from collections.abc import Mapping
from http import HTTPStatus
from pathlib import Path
from typing import Any, Final, Literal

from cortex.apps.desktop_shell.mistakes import note
from cortex.apps.desktop_shell.views.days import export
from cortex.apps.desktop_shell.views.settings import linking
from cortex.libs.auth import load_token_or_none
from cortex.libs.config.settings import CortexConfig
from cortex.libs.schemas.storage import StorageCopyResponse, StorageDeleteResponse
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
_DIRECTLY: Final = urllib.request.build_opener(urllib.request.ProxyHandler({}))
"""A proxy, set in the environment or for the whole Mac, knows no way to this Mac's own ports."""


class Refused(Exception):
    """Why not, in Cortex's own words."""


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


def show_the_window(config: CortexConfig) -> Literal["", "no window", "other account", "no answer"]:
    """Of the Cortex that runs already. Says why not, if it has not come."""

    try:
        raised = _ask(config, "/dashboard/raise", within=_AT_ONCE)["raised"]
    except Refused as error:
        # The key is in the home of whoever has opened that one.
        code = getattr(error.__cause__, "code", None)
        locked = code in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN)
        return "other account" if locked else "no answer"
    return "" if raised else "no window"


def why(error: Exception) -> str:
    """What to say to the person about an errand that has failed."""

    if isinstance(error, Refused):
        return sentence(str(error))
    note("an errand", error)
    return f"Something went wrong here. {_LOG}"


def _ask(
    config: CortexConfig, path: str, what: object = None, *, within: float = _WITHIN
) -> Any:
    request = urllib.request.Request(
        f"http://{config.api.host}:{config.api.port}{path}", method="POST",
        data=b"" if what is None else json.dumps(what).encode(),
        headers={"Content-Type": "application/json", "X-Cortex-Auth-Token": load_token_or_none() or ""},
    )  # fmt: skip
    try:
        with _DIRECTLY.open(request, timeout=within) as answer:
            return json.loads(answer.read())
    except urllib.error.HTTPError as error:
        logger.error("Cortex has refused %s: %d", path.partition("?")[0], error.code)
        raise _refused(error) from error
    except (OSError, ValueError) as error:
        logger.error("Cortex has not answered %s: %s", path, type(error).__name__)
        nobody = isinstance(getattr(error, "reason", error), ConnectionRefusedError)
        raise Refused(_NOT_RUNNING if nobody else _NO_ANSWER) from error


def _refused(error: urllib.error.HTTPError) -> Refused:
    """With its reason, if it has given one."""

    if error.code == HTTPStatus.TOO_MANY_REQUESTS:
        return Refused(_TOO_OFTEN)
    try:
        reason = json.loads(error.read())["detail"]
    except (OSError, ValueError, KeyError, TypeError):
        reason = None
    said = reason if isinstance(reason, str) and reason else _LOG
    return Refused(said)


__all__ = [
    "Refused", "erase_everything", "make_another_key", "press_about_macs", "save_copy",
    "show_the_window", "why",
]
