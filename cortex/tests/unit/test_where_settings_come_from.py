"""Of several places that name a setting, the one nearest to the person counts."""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

import pytest

from cortex.libs.config import settings
from cortex.libs.config.ports import HTTP_API_PORT, WEBSOCKET_PORT
from cortex.libs.config.settings import CortexConfig, NotUnderstood, get_config
from cortex.services.runtime_daemon import _open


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


@pytest.mark.parametrize("where", ["in the file", "in the environment"])
def test_nobody_can_open_the_ports_to_the_network(
    app: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    """A line from when that could be set is passed over, like any other that nobody knows."""

    if where == "in the file":
        (app[1] / ".env").write_text("CORTEX_API__HOST=0.0.0.0\n")
    else:
        monkeypatch.setenv("CORTEX_API__HOST", "0.0.0.0")
    assert (_read().api.port, "0.0.0.0" in str(_read())) == (HTTP_API_PORT, False)
    with _open(0) as door:
        assert door.getsockname()[0] == "127.0.0.1"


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
        "cortex.libs.utils.secrets.read", lambda *_, **__: pytest.fail("a setting is no key")
    )
    get_config.cache_clear()
    before = dict(os.environ)
    get_config()
    assert dict(os.environ) == before
    get_config.cache_clear()


def test_what_cannot_be_read_is_called_by_its_name_and_never_by_what_stands_there(
    app: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """To ask another region instead would send something elsewhere than somebody has meant. So Cortex
    does not start, and says where to look."""

    monkeypatch.setenv("CORTEX_LLM__BEDROCK__AWS_REGION", "eu-cenral")
    monkeypatch.setenv("CORTEX_API__PORT", "ninety")
    with pytest.raises(NotUnderstood) as caught:
        get_config()
    said = "".join(traceback.format_exception(caught.value)) + caught.value.helps
    assert "eu-cenral" not in said and "ninety" not in said
    assert caught.value.helps == (
        "It can’t read what CORTEX_LLM__BEDROCK__AWS_REGION and CORTEX_API__PORT are set to. Change that in"
        " ~/Library/Application Support/Cortex/.env, or in the environment, and open it again."
    )


def test_a_study_that_lacks_something_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORTEX_EVAL__RESEARCH__ENABLED", "true")
    get_config.cache_clear()
    with pytest.raises(NotUnderstood, match="CORTEX_EVAL__RESEARCH: .*requires study_id") as caught:
        get_config()
    assert "what CORTEX_EVAL__RESEARCH is set to" in caught.value.helps
