"""Of several places that name a setting, the one nearest to the person counts."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from cortex.libs.config import settings
from cortex.libs.config.ports import WEBSOCKET_PORT
from cortex.libs.config.settings import CortexConfig, get_config


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """As in ``Cortex.app``: the folder of the app, and the one of the person."""

    inside, home = tmp_path / "inside", tmp_path / "home"
    own = home / "Library" / "Application Support" / "Cortex"
    inside.mkdir()
    own.mkdir(parents=True)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(inside), raising=False)
    monkeypatch.setattr(settings.Path, "home", lambda: home)
    get_config.cache_clear()
    return inside, own


def _read() -> CortexConfig:
    return CortexConfig(_env_file=settings._env_files())  # type: ignore[call-arg]


def test_the_app_brings_no_settings_but_the_defaults(app: tuple[Path, Path]) -> None:
    """One that lay in the app would hold for everybody, and nobody could see where it comes from."""

    inside, own = app
    (inside / ".env").write_text("CORTEX_API__PORT=1111\nCORTEX_API__WS_PORT=3333\n")
    (own / ".env").write_text("CORTEX_API__PORT=2222\n")
    assert (_read().api.port, _read().api.ws_port) == (2222, WEBSOCKET_PORT)


def test_the_environment_goes_before_both(
    app: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    (app[1] / ".env").write_text("CORTEX_API__PORT=2222\n")
    monkeypatch.setenv("CORTEX_API__PORT", "4444")
    assert _read().api.port == 4444


def test_while_developing_the_file_of_this_mac_goes_before_the_shared_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("CORTEX_API__PORT=1111\n")
    (tmp_path / ".env.local").write_text("CORTEX_API__PORT=2222\n")
    assert _read().api.port == 2222


@pytest.mark.parametrize(("wanted", "found"), [("./storage", None), ("/elsewhere", "/elsewhere")])
def test_the_app_keeps_its_data_with_the_person_and_not_where_it_was_started(
    app: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, wanted: str, found: str | None
) -> None:
    monkeypatch.setenv("CORTEX_STORAGE__PATH", wanted)
    assert get_config().storage.path == (found or str(app[1] / "Data"))
    get_config.cache_clear()


def test_to_read_the_settings_puts_nothing_into_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every program that Cortex starts would inherit it, a key among them."""

    monkeypatch.setattr(
        "cortex.libs.utils.secrets.get_password_safe",
        lambda *_: pytest.fail("a setting is no key"),
    )
    get_config.cache_clear()
    before = dict(os.environ)
    get_config()
    assert dict(os.environ) == before
    get_config.cache_clear()
