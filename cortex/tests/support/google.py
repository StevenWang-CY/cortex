"""A sign-in at Google, as its command line leaves one on a Mac. Nobody is behind it."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

TOKEN = "ya29.a-pass-for-an-hour"


def signed_in(
    patch: pytest.MonkeyPatch, folder: Path, *, project: str = "a-shop", file: str = "", **more: Any
) -> Path:
    """Write the file, and have Google hand out ``TOKEN`` for it without being asked."""

    from google.oauth2 import credentials

    def refresh(self: Any, request: Any) -> None:
        self.token, self.expiry = TOKEN, None

    patch.setattr(credentials.Credentials, "refresh", refresh)
    return write_sign_in(patch, folder, project=project, file=file, **more)


def write_sign_in(
    patch: pytest.MonkeyPatch, folder: Path, *, project: str = "a-shop", file: str = "", **more: Any
) -> Path:
    """What ``gcloud auth application-default login`` writes."""

    written = folder / "application_default_credentials.json"
    signed = {
        "type": "authorized_user", "client_id": "1.apps.googleusercontent.com",
        "client_secret": "not-a-secret-of-anybody", "refresh_token": "1//a-long-word",
        "account": "somebody@example.org", **({"quota_project_id": project} if project else {}),
        **more,
    }  # fmt: skip
    written.write_text(file or json.dumps(signed), encoding="utf-8")
    patch.setenv("CLOUDSDK_CONFIG", str(folder))
    return written
