"""The browsers of this Mac are told where Cortex is, and nobody but our extension may ask it."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from cortex.scripts import install_native_host as installer

APP_HOST = Path("Contents") / "MacOS" / installer.PACKAGED_HOST_EXECUTABLE
OURS = [f"chrome-extension://{installer.FIXED_EXTENSION_ID}/"]
CHROME, EDGE = "Google Chrome", "Microsoft Edge"


@pytest.fixture(autouse=True)
def folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    found = {CHROME: tmp_path / "Google" / "Chrome", EDGE: tmp_path / "Microsoft Edge"}
    monkeypatch.setattr(installer, "BROWSER_PROFILES", {name: str(f) for name, f in found.items()})
    monkeypatch.setattr(installer, "DEVELOPMENT_HOST_DIR", str(tmp_path / "hosts"))
    monkeypatch.setattr(installer, "APP", str(tmp_path / "Cortex.app"))
    return found


def host(path: Path, says: str = '{"command": "status", "status": "stopped"}', code: int = 0) -> Path:
    """One that notes what it was asked, and says this."""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"#!{sys.executable}\n"
        "import pathlib, sys\n"
        "length = int.from_bytes(sys.stdin.buffer.read(4), 'little')\n"
        "asked = sys.stdin.buffer.read(length).decode()\n"
        "pathlib.Path(__file__ + '.asked').write_text(sys.argv[1] + ' ' + asked)\n"
        f"said = {says.encode()!r}\n"
        "sys.stdout.buffer.write(len(said).to_bytes(4, 'little') + said)\n"
        f"sys.exit({code})\n"
    )
    path.chmod(0o755)
    return path


def manifest(browser: str) -> dict[str, object]:
    found: dict[str, object] = json.loads(installer._manifest_path(browser).read_text("utf-8"))
    return found


def app(tmp_path: Path) -> str:
    host(tmp_path / "Cortex.app" / APP_HOST)
    return str(tmp_path / "Cortex.app")


# -- telling them -------------------------------------------------------------


def test_only_the_browser_that_somebody_has_chosen_is_told(
    tmp_path: Path, folders: dict[str, Path]
) -> None:
    """Also if it was never started before."""

    assert installer.install(project_root=app(tmp_path), target_browsers=("Chrome",)) is True
    assert not folders[EDGE].exists()
    assert manifest("Chrome") == {
        "name": "com.cortex.launcher", "description": "Starts and stops Cortex for its extension",
        "path": str(tmp_path / "Cortex.app" / APP_HOST), "type": "stdio", "allowed_origins": OURS,
    }  # fmt: skip
    assert os.stat(installer._manifest_path("chrome")).st_mode & 0o777 == 0o644
    asked = (tmp_path / "Cortex.app" / f"{APP_HOST}.asked").read_text()
    assert asked == f'{OURS[0]} {{"command": "status"}}', "as the browser asks"


def test_no_other_extension_may_ask_whatever_it_is_called(
    tmp_path: Path, folders: dict[str, Path]
) -> None:
    """The host hands over the key of this Mac. Others are called Cortex too."""

    profile = folders[CHROME] / "Default"
    profile.mkdir(parents=True)
    entry = {"manifest": {"name": "Cortex"}, "path": "/work/cortex/build"}
    (profile / "Preferences").write_text(json.dumps({"extensions": {"settings": {"a" * 32: entry}}}))
    installer.install(project_root=app(tmp_path))
    assert manifest(CHROME)["allowed_origins"] == OURS


def test_without_a_choice_it_is_every_browser_that_is_there(
    tmp_path: Path, folders: dict[str, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert installer.install(project_root=app(tmp_path)) is False
    folders[EDGE].mkdir()
    assert installer.install(project_root=app(tmp_path)) is True
    assert capsys.readouterr().out == "Microsoft Edge knows where Cortex is.\n"
    assert not folders[CHROME].exists()


def test_a_browser_that_nobody_knows_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Netscape"):
        installer.install(project_root=app(tmp_path), target_browsers=("Netscape",))


@pytest.mark.parametrize(
    ("says", "code"),
    [
        ('{"command": "status", "status": "ok"}', 0), ('{"status": "stopped"}', 0), ("[]", 0),
        ("nothing", 0), ('{"command": "status", "status": "stopped"}', 1),
    ],
)  # fmt: skip
def test_a_host_that_does_not_answer_is_told_to_nobody(
    tmp_path: Path, folders: dict[str, Path], says: str, code: int
) -> None:
    host(tmp_path / "Cortex.app" / APP_HOST, says, code)
    with pytest.raises(RuntimeError, match="does not answer as it should"):
        installer.install(project_root=str(tmp_path / "Cortex.app"), target_browsers=("Chrome",))
    assert not folders[CHROME].exists()


def test_the_app_never_runs_the_host_with_a_python_of_this_mac(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="CortexNativeHost is missing in Cortex.app"):
        installer.install(project_root=str(tmp_path / "Cortex.app"), target_browsers=("Chrome",))
    assert not (tmp_path / "hosts").exists()


# -- a checkout ---------------------------------------------------------------


def test_a_checkout_runs_the_host_with_its_own_python(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The one that runs this may be another one, and does not have the package."""

    monkeypatch.delenv("CORTEX_NATIVE_HOST_PYTHON", raising=False)
    with monkeypatch.context() as patch:
        patch.setattr(installer, "__file__", str(tmp_path / "cortex" / "scripts" / "install.py"))
        assert installer._python() == os.path.abspath(sys.executable)
        python = tmp_path / "cortex" / ".venv" / "bin" / "python"
        python.parent.mkdir(parents=True)
        python.write_text("")
        python.chmod(0o755)
        assert installer._python() == str(python)
        monkeypatch.setenv("CORTEX_NATIVE_HOST_PYTHON", sys.executable)
        assert installer._python() == os.path.abspath(sys.executable)


def test_the_host_of_a_checkout_is_a_copy_that_names_its_python(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """This starts the real one, and it answers."""

    monkeypatch.setenv("CORTEX_NATIVE_HOST_PYTHON", sys.executable)
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(entry for entry in sys.path if entry))
    assert installer.install(target_browsers=("Edge",)) is True
    copy = tmp_path / "hosts" / "native_host.py"
    first, _, below = copy.read_text("utf-8").partition("\n")
    source = Path(installer.__file__).with_name("native_host.py").read_text("utf-8")
    assert (first, below) == (f"#!{sys.executable}", source.partition("\n")[2])
    assert manifest("edge")["path"] == str(copy)
    assert installer.verify_browser_installation("Edge").ok


# -- looking ------------------------------------------------------------------


def test_whoever_was_told_can_reach_cortex_and_whoever_was_not_cannot(tmp_path: Path) -> None:
    installer.install(project_root=app(tmp_path), target_browsers=("Chrome",))
    assert installer.verify_browser_installation("Chrome").ok
    edge = installer.verify_browser_installation("Edge")
    assert (edge.ok, edge.error) == (False, "nobody has told this browser where Cortex is")


def test_a_browser_that_an_older_version_has_told_need_not_be_told_again(tmp_path: Path) -> None:
    installer.install(project_root=app(tmp_path), target_browsers=("Chrome",))
    older = {**manifest("Chrome"), "description": "Cortex daemon launcher for browser extension"}
    installer._manifest_path("Chrome").write_text(json.dumps(older))
    assert installer.verify_browser_installation("Chrome").ok


@pytest.mark.parametrize(
    "change",
    [
        {"path": "/tmp/somebody/else"}, {"allowed_origins": []}, {"allowed_origins": None},
        {"allowed_origins": [*OURS, f"chrome-extension://{'a' * 32}/"]}, {"type": "socket"},
        {"name": "com.other.host"},
    ],
)
def test_nothing_else_is_started_or_taken_for_ours(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: dict[str, object]
) -> None:
    installer.install(project_root=app(tmp_path), target_browsers=("Chrome",))
    installer._manifest_path("Chrome").write_text(json.dumps({**manifest("Chrome"), **change}))
    monkeypatch.setattr(installer, "_probe", lambda _: pytest.fail("somebody else's program"))
    found = installer.verify_browser_installation("Chrome")
    assert (found.ok, found.error) == (False, "this browser was told something else")


@pytest.mark.parametrize("text", ["", "{", "[]", "null"])
def test_a_manifest_that_nobody_can_read_is_none(tmp_path: Path, text: str) -> None:
    installer.install(project_root=app(tmp_path), target_browsers=("Chrome",))
    installer._manifest_path("Chrome").write_text(text)
    assert not installer.verify_browser_installation("Chrome").ok


def test_an_app_that_has_moved_away_is_noticed(tmp_path: Path) -> None:
    installer.install(project_root=app(tmp_path), target_browsers=("Chrome",))
    (tmp_path / "Cortex.app").rename(tmp_path / "Elsewhere.app")
    found = installer.verify_browser_installation("Chrome")
    assert found.error.startswith("the native host cannot be started")


@pytest.mark.parametrize(("installed", "code"), [(True, 0), (False, 1)])
def test_whoever_runs_it_in_a_script_learns_whether_there_was_a_browser(
    monkeypatch: pytest.MonkeyPatch, installed: bool, code: int
) -> None:
    monkeypatch.setattr(installer, "install", lambda: installed)
    assert installer.main() == code
