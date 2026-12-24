"""What is asked of Cortex over HTTP: a copy of everything, erasing it, another key, and one
request to Claude. No Qt.

It takes longer than a letter may, and each of these waits for the answer: it is something for
``Errands``. If it went wrong it raises ``Refused``, and :func:`why` says it to the person.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final
from urllib.parse import quote

from cortex.apps.desktop_shell.views.claude.outcome import NO_ANSWER, NOT_RUNNING
from cortex.apps.desktop_shell.views.days import export
from cortex.libs.auth import load_token_or_none
from cortex.libs.config.settings import CortexConfig
from cortex.libs.schemas.storage import StorageCopyResponse, StorageDeleteResponse
from cortex.services.presentation.words import sentence

logger = logging.getLogger(__name__)

_WITHIN: Final = 55.0
"""Seconds. The page gives up after a minute."""
_LOG: Final = "Its log says what happened."
_DIRECTLY: Final = urllib.request.build_opener(urllib.request.ProxyHandler({}))
"""A proxy, set in the environment or for the whole Mac, knows no way to this Mac's own ports."""


class Refused(Exception):
    """Why not, in Cortex's own words. ``went`` says whether a request had left this Mac, if that
    is what it is about and somebody knows."""

    def __init__(self, why: str, went: bool | None = None) -> None:
        super().__init__(why)
        self.went = went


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


def erase_everything(config: CortexConfig) -> tuple[str, ...]:
    """Here, in the browser and in the editor. Says what may be left, in sentences."""

    asked = {"scopes": ["all"], "confirmation": "DELETE CORTEX DATA"}
    return StorageDeleteResponse.model_validate(_ask(config, "/storage/delete", asked)).may_stay


def make_another_key(config: CortexConfig) -> None:
    """Whoever has the old one can do nothing with it any more. Browser and editor get the new
    one by themselves."""

    _ask(config, "/key/another")


def show_the_window(config: CortexConfig) -> bool:
    """Of the Cortex that runs already. Says whether it has one."""

    return bool(_ask(config, "/dashboard/raise")["raised"])


def prepare_request(config: CortexConfig, wished: Mapping[str, Any]) -> dict[str, Any]:
    """What Claude would get now, word for word. It is made here, and nothing goes."""

    asked = {"selection": wished.get("selection") or {}, "extra_context": wished.get("extra_context") or ""}
    return dict(_ask(config, "/privacy/context/preview/current", asked))


def send_request(config: CortexConfig, prepared: str, phrase: str) -> dict[str, Any]:
    """Let exactly that go, once, and bring back what Claude has written."""

    asked = {"preview_id": prepared, "confirmation_phrase": phrase}
    return dict(_ask(config, "/privacy/context/confirm", asked))


def drop_request(config: CortexConfig, prepared: str) -> None:
    """Nobody wants it any more."""

    _ask(config, f"/privacy/context/preview/{quote(prepared, safe='')}", method="DELETE")


def why(error: Exception) -> str:
    """What to say to the person about an errand that has failed."""

    return sentence(str(error)) if isinstance(error, Refused) else f"Something went wrong here. {_LOG}"


def _ask(config: CortexConfig, path: str, what: object = None, *, method: str = "POST") -> Any:
    request = urllib.request.Request(
        f"http://{config.api.host}:{config.api.port}{path}", method=method,
        data=json.dumps(what).encode() if what is not None else b"" if method == "POST" else None,
        headers={"Content-Type": "application/json", "X-Cortex-Auth-Token": load_token_or_none() or ""},
    )  # fmt: skip
    try:
        with _DIRECTLY.open(request, timeout=_WITHIN) as answer:
            return json.loads(answer.read())
    except urllib.error.HTTPError as error:
        logger.error("Cortex has refused %s: %d", path.partition("?")[0], error.code)
        raise _refused(error) from error
    except (OSError, ValueError) as error:
        logger.error("Cortex has not answered %s: %s", path, type(error).__name__)
        nobody = isinstance(getattr(error, "reason", error), ConnectionRefusedError)
        raise Refused(NOT_RUNNING if nobody else NO_ANSWER) from error


def _refused(error: urllib.error.HTTPError) -> Refused:
    """With its reason, if it has given one."""

    try:
        detail = json.loads(error.read())["detail"]
    except (OSError, ValueError, KeyError, TypeError):
        detail = None
    went = detail.get("went") if isinstance(detail, dict) else None
    reason = detail.get("reason") if isinstance(detail, dict) else detail
    said = reason if isinstance(reason, str) and reason else _LOG
    return Refused(said, went if isinstance(went, bool) else None)


__all__ = [
    "Refused", "drop_request", "erase_everything", "make_another_key", "prepare_request", "save_copy",
    "send_request", "show_the_window", "why",
]
