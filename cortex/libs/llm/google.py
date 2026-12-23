"""The sign-in that Google's own programs keep on this Mac.

``gcloud auth application-default login`` writes it into a file. Cortex reads that file and asks
Google for a pass, which is good for an hour. It looks nowhere else: left alone, Google's
library would go on to ask the network whether this is one of their own machines.
"""

from __future__ import annotations

import json
import os
import threading
from functools import partial
from pathlib import Path
from typing import Any, Final

from cortex.libs.config.settings import LLMConfig
from cortex.libs.llm.keys import Pass

_MAY: Final = "https://www.googleapis.com/auth/cloud-platform"
_FILE: Final = "application_default_credentials.json"
_WITHIN: Final = 10
"""Seconds, for Google to answer with a pass."""


class SignedOut(Exception):
    """There is a sign-in, and Google does not take it any more."""


class NobodyPays(Exception):
    """There is a sign-in, and nobody has said which project pays for what is asked."""


class SignIn:
    """What opens Google, as it is kept in ``file``."""

    def __init__(self, file: Path, project: str) -> None:
        self._file = file
        self._project = project
        self._credentials: Any = None
        self._one_at_a_time = threading.Lock()

    def show(self) -> Pass:
        """A pass that is good now. Raises :class:`SignedOut`, or ``ConnectionError`` if Google
        cannot be reached or has trouble of its own."""

        with self._one_at_a_time:
            trouble = self._refresh()
            if trouble is None:
                return Pass(str(self._credentials.token), self._project)
        raise trouble

    def _refresh(self) -> Exception | None:
        """Have a pass that is good now. Returns what went wrong. The words of Google's library
        may name the account, so only the kind of the error is passed on."""

        from google.auth import exceptions
        from google.auth.transport.requests import Request

        try:
            if self._credentials is None:
                self._credentials = _load(self._file)
            if not self._credentials.valid:
                self._credentials.refresh(partial(Request(), timeout=_WITHIN))
        except (exceptions.GoogleAuthError, OSError, ValueError) as error:
            passes = isinstance(error, exceptions.TransportError)
            if passes or getattr(error, "retryable", False):
                return ConnectionError("Google does not answer now")
            return SignedOut(type(error).__name__)
        return None


def _load(file: Path) -> Any:
    from google import auth
    from google.auth import credentials

    library: Any = auth
    kinds: Any = credentials
    found, _ = library.load_credentials_from_file(str(file))
    return kinds.with_scopes_if_required(found, [_MAY])


class SignIns:
    """What :class:`~cortex.libs.llm.keys.Keys` is for the others."""

    def find(self, config: LLMConfig) -> SignIn | None:
        """The sign-in, or ``None`` if there is none. Nobody is asked, and nothing is loaded.

        Raises :class:`NobodyPays` if neither the sign-in nor a setting names a project.
        """

        named = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
        folder = os.environ.get("CLOUDSDK_CONFIG") or Path.home() / ".config" / "gcloud"
        file = Path(named) if named else Path(folder) / _FILE
        try:
            says = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(says, dict):
            return None
        project = (
            config.google_project
            or os.environ.get("GOOGLE_CLOUD_PROJECT")
            or says.get("project_id")
            or says.get("quota_project_id")
        )
        if not project:
            raise NobodyPays
        return SignIn(file, str(project))


__all__ = ["NobodyPays", "SignIn", "SignIns", "SignedOut"]
