"""The key of this Mac: made once, for this person's eyes, and compared exactly."""

from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

import pytest

from cortex.libs.auth.local_token import (
    load_or_create_token,
    verify_token,
)


def test_load_or_create_token_is_idempotent(tmp_path: Path) -> None:
    token_file = tmp_path / "auth.token"
    first = load_or_create_token(token_file)
    second = load_or_create_token(token_file)
    assert first == second
    assert token_file.exists()


def test_token_file_is_user_only_readable(tmp_path: Path) -> None:
    if sys.platform.startswith("win"):
        pytest.skip("POSIX permission semantics do not apply on Windows")
    token_file = tmp_path / "auth.token"
    load_or_create_token(token_file)
    mode = stat.S_IMODE(os.stat(token_file).st_mode)
    # 0o600: read+write owner, nothing else.
    assert mode == 0o600, f"expected 0o600 got 0o{mode:o}"


def test_verify_token_rejects_missing(tmp_path: Path) -> None:
    token_file = tmp_path / "auth.token"
    load_or_create_token(token_file)
    assert verify_token(None, path=token_file) is False
    assert verify_token("", path=token_file) is False


def test_verify_token_rejects_wrong(tmp_path: Path) -> None:
    token_file = tmp_path / "auth.token"
    load_or_create_token(token_file)
    assert verify_token("definitely-not-the-real-token", path=token_file) is False


def test_verify_token_accepts_correct(tmp_path: Path) -> None:
    token_file = tmp_path / "auth.token"
    token = load_or_create_token(token_file)
    assert verify_token(token, path=token_file) is True


def test_load_or_create_token_replaces_truncated_file(tmp_path: Path) -> None:
    token_file = tmp_path / "auth.token"
    token_file.write_text("short", encoding="utf-8")
    rebuilt = load_or_create_token(token_file)
    assert rebuilt != "short"
    assert len(rebuilt) >= 32
