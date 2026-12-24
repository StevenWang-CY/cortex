"""Finding and connecting browsers and editors, on a Mac that is made of folders."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from cortex import __version__
from cortex.apps.desktop_shell.views.programs import extension, this_mac
from cortex.apps.desktop_shell.views.programs.known import KNOWN
from cortex.apps.desktop_shell.views.programs.model import Found
from cortex.apps.desktop_shell.views.programs.this_mac import (
    MISPLACED,
    CannotConnect,
    Installed,
    ThisMac,
)
from cortex.scripts import install_native_host as native_host

PROGRAMS = {program.id: program for program in KNOWN}
OURS = native_host.FIXED_EXTENSION_ID
SOMEBODY_ELSES = "a" * 32


class Folders:
    """A Mac in a folder: applications, a home, and a copy of Cortex with all its parts."""

    def __init__(self, root: Path) -> None:
        self.applications, self.home = root / "Applications", root / "home"
        self.cortex = self.applications / "Cortex.app"
        self.opens_pages: Path | None = None
        self.elsewhere: dict[str, Path] = {}
        """Where macOS has seen a program that is in none of the usual folders."""
        self.home.mkdir(parents=True)
        parts = self.cortex / "Contents" / "Resources"
        for browser in ("chrome", "edge"):
            (parts / f"browser_extension_{browser}").mkdir(parents=True)
            (parts / f"browser_extension_{browser}" / "manifest.json").write_text("{}")
        (parts / f"cortex-somatic-{__version__}.vsix").write_text("")

    def mac(self, **more: Any) -> ThisMac:
        return ThisMac(**{
            "packaged": True, "home": self.home, "app": self.cortex,
            "applications": (self.applications, self.home / "Applications"),
            "runs_from": str(self.cortex / "Contents/MacOS/Cortex"),
            "opens_pages": lambda: self.opens_pages, "find": self.elsewhere.get, **more,
        })

    def install(self, name: str, where: Path | None = None) -> Installed:
        program = PROGRAMS[name]
        app = (where or self.applications) / program.bundle
        app.mkdir(parents=True)
        if program.tool:
            tool = app / "Contents/Resources/app/bin" / program.tool
            tool.parent.mkdir(parents=True)
            tool.write_text("")
        return Installed(program, app)

    def editor_keeps(self, name: str, text: str) -> None:
        folder = self.home / PROGRAMS[name].keeps / "extensions"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "extensions.json").write_text(text)

    def browser_keeps(self, text: str, profile: str = "Default", file: str = "Secure Preferences") -> None:
        """Chrome and Edge have the same, each in a folder of its own."""

        for browser in ("Google Chrome", "Microsoft Edge"):
            folder = self.home / browser / profile
            folder.mkdir(parents=True, exist_ok=True)
            (folder / file).write_text(text)


@pytest.fixture
def folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Folders:
    made = Folders(tmp_path)
    for browser in ("Google Chrome", "Microsoft Edge"):
        monkeypatch.setitem(native_host.BROWSER_PROFILES, browser, str(made.home / browser))
    return made


@pytest.fixture
def ran(monkeypatch: pytest.MonkeyPatch) -> list[tuple[list[str], dict[str, Any]]]:
    """Every program that would have been started. None is."""

    started: list[tuple[list[str], dict[str, Any]]] = []
    monkeypatch.setattr(
        subprocess, "run", lambda command, **how: started.append((list(command), how))
    )
    return started


@pytest.fixture(autouse=True)
def nothing_is_introduced(monkeypatch: pytest.MonkeyPatch) -> None:
    def install(**_: Any) -> None:
        pytest.fail("this would write into the profile of a browser")

    monkeypatch.setattr(native_host, "install", install)


# -- which there are --------------------------------------------------------


def test_what_is_in_either_folder_of_applications_is_found(folders: Folders) -> None:
    folders.install("vscode")
    folders.install("chrome", folders.home / "Applications")
    found = folders.mac().installed()
    assert [one.program.id for one in found] == ["chrome", "vscode"]
    assert found[0].app == folders.home / "Applications" / "Google Chrome.app"


def test_the_browser_somebody_uses_comes_first(folders: Folders) -> None:
    folders.install("chrome")
    folders.opens_pages = folders.install("edge").app
    folders.install("cursor")
    assert [one.program.id for one in folders.mac().installed()] == ["edge", "chrome", "cursor"]
    folders.opens_pages = Path("/Applications/Safari.app")
    assert [one.program.id for one in folders.mac().installed()] == ["chrome", "edge", "cursor"]


def test_one_that_lies_somewhere_else_is_found_where_macos_knows_it(folders: Folders) -> None:
    downloads = folders.home / "Downloads"
    lies = {name: folders.install(name, downloads / name).app for name in ("chrome", "vscodium", "edge")}
    folders.elsewhere = {PROGRAMS[name].maker_calls_it: app for name, app in lies.items()}
    assert [(one.program.id, one.app) for one in folders.mac().installed()] == [
        ("chrome", lies["chrome"]), ("edge", lies["edge"]), ("vscodium", lies["vscodium"]),
    ]
    usual = folders.install("chrome")
    assert folders.mac().installed()[0] == usual, "this is the one that somebody opens"


def test_one_in_the_trash_or_one_that_is_gone_is_none(folders: Folders) -> None:
    """macOS remembers a program for a while after it was thrown away."""

    thrown = folders.install("cursor", folders.home / ".Trash").app
    folders.elsewhere = {
        PROGRAMS["cursor"].maker_calls_it: thrown,
        PROGRAMS["edge"].maker_calls_it: folders.home / "Downloads" / "Microsoft Edge.app",
    }
    assert folders.mac().installed() == []


@pytest.mark.parametrize(("packaged", "runs_from", "there", "misplaced"), [
    (True, "/Applications/Cortex.app/Contents/MacOS/Cortex", True, False),
    (True, "/private/var/folders/x/AppTranslocation/1/d/Cortex.app/Contents/MacOS/Cortex", True, True),
    (True, "/Volumes/Cortex/Cortex.app/Contents/MacOS/Cortex", False, True),
    (False, "/usr/bin/python3", False, False),
])
def test_a_copy_that_nothing_can_find_tomorrow_says_so(
    folders: Folders, packaged: bool, runs_from: str, there: bool, misplaced: bool
) -> None:
    app = folders.cortex if there else folders.applications / "Elsewhere.app"
    runs_from = runs_from.replace("/Applications/Cortex.app", str(folders.cortex))
    why_not = folders.mac(packaged=packaged, runs_from=runs_from, app=app).misplaced
    assert why_not == (MISPLACED if misplaced else "")


def test_an_older_cortex_in_the_right_place_does_not_make_this_one_found(folders: Folders) -> None:
    """A browser would be given the extension and the helper of that one."""

    assert folders.cortex.is_dir()
    assert folders.mac(runs_from=str(folders.home / "Downloads/Cortex.app/Contents/MacOS/Cortex")).misplaced


def test_one_of_another_name_in_the_right_folder_hears_what_it_has_to_be_called(folders: Folders) -> None:
    """The Finder calls it "Cortex 2" if somebody keeps both. And it offers that if the old one is open,
    for then it cannot be replaced."""

    beside = str(folders.applications / "Cortex 2.app" / "Contents/MacOS/Cortex")
    assert folders.mac(runs_from=beside).misplaced == (
        "Nothing can find Cortex under this name. Put the older one into the Trash, call this one “Cortex”,"
        " and open it again."
    )
    folders.cortex.rename(folders.home / "Cortex.app")
    assert folders.mac(runs_from=beside).misplaced == (
        "Nothing can find Cortex under this name. Call this one “Cortex”, and open it again."
    )
    in_a_folder = folders.applications / "Mine/Cortex.app/Contents/MacOS/Cortex"
    assert folders.mac(runs_from=str(in_a_folder)).misplaced == MISPLACED


# -- how each stands --------------------------------------------------------


def test_an_editor_has_the_extension_if_its_own_list_has_it(folders: Folders) -> None:
    editor, mac = folders.install("vscode"), folders.mac()
    assert mac.look(editor) == Found(False), "it has never kept a list"
    ours = {"identifier": {"id": "Cortex.cortex-somatic"}, "version": __version__}
    folders.editor_keeps("vscode", json.dumps([{"identifier": {"id": "ms-python.python"}}, ours]))
    assert mac.look(editor) == Found(True)
    folders.editor_keeps("vscode", "[]")
    (folders.home / ".vscode/extensions/cortex.cortex-somatic-0.6.0").mkdir()
    assert mac.look(editor) == Found(False), "a folder may stay behind"


@pytest.mark.parametrize(("version", "old"), [
    ("0.4.0", True), ("0.6.0", True), (__version__, False), ("99.0.0", False), ("", False), (None, False),
    ("next", False),
])
def test_an_editor_may_still_have_the_extension_of_an_earlier_cortex(
    folders: Folders, version: str | None, old: bool
) -> None:
    """It keeps what was put into it, whatever becomes of the app. What says nothing that can be read
    is not called old."""

    ours: dict[str, Any] = {"identifier": {"id": "cortex.cortex-somatic"}}
    folders.editor_keeps("vscode", json.dumps([ours if version is None else {**ours, "version": version}]))
    assert folders.mac().glance(folders.install("vscode")) == Found(True, old=old)


@pytest.mark.parametrize("text", ["", "{", "{}", "[3]", '[{"identifier": null}]', "null"])
def test_a_list_that_cannot_be_read_says_nothing(folders: Folders, text: str) -> None:
    editor = folders.install("cursor")
    folders.editor_keeps("cursor", text)
    assert folders.mac().look(editor) == Found(False)


def entries(*ids: str, **entry: Any) -> str:
    return json.dumps({"extensions": {"settings": {id: {"path": "/elsewhere", **entry} for id in ids}}})


@pytest.mark.parametrize(("kept", "ok", "found"), [
    (entries(OURS), True, Found(True)),
    (entries(OURS), False, Found(True, reaches=False)),
    (entries(), False, Found(False, reaches=False)),
    (entries(SOMEBODY_ELSES), True, Found(False)),
    ("{", True, Found(False)),
])
def test_a_browser_is_asked_as_it_would_ask_cortex(
    folders: Folders, monkeypatch: pytest.MonkeyPatch, kept: str, ok: bool, found: Found
) -> None:
    """An entry of an older version has another name. The browser keeps it and does not run it."""

    asked: list[str] = []

    def verify(browser: str) -> SimpleNamespace:
        asked.append(browser)
        return SimpleNamespace(ok=ok, error="" if ok else "no manifest")

    monkeypatch.setattr(native_host, "verify_browser_installation", verify)
    folders.browser_keeps(kept)
    assert folders.mac().look(folders.install("edge")) == found
    assert asked == ["Microsoft Edge"]


@pytest.mark.parametrize("off", [{"disable_reasons": [1]}, {"disable_reasons": 1}, {"state": 0}])
def test_an_extension_that_somebody_has_switched_off_is_there_and_does_nothing(
    folders: Folders, off: dict[str, Any]
) -> None:
    chrome, mac = folders.install("chrome"), folders.mac()
    folders.browser_keeps(entries(OURS, **off))
    assert mac.glance(chrome) == Found(True, enabled=False)
    folders.browser_keeps(entries(OURS, state=1, disable_reasons=[]), profile="Profile 1")
    assert mac.glance(chrome) == Found(True), "in another profile it is on"


def test_profiles_are_read_again_only_when_they_have_changed(
    folders: Folders, monkeypatch: pytest.MonkeyPatch
) -> None:
    """They are megabytes long, and somebody asks every other second."""

    reads: list[int] = []
    read = extension._in_profiles

    def reading(files: Iterable[Path]) -> Found:
        reads.append(1)
        return read(files)

    monkeypatch.setattr(extension, "_in_profiles", reading)
    folders.browser_keeps(entries())
    chrome, mac = folders.install("chrome"), folders.mac()
    assert [mac.glance(chrome) for _ in range(5)] == [Found(False)] * 5 and len(reads) == 1
    folders.browser_keeps(entries(OURS), file="Preferences")
    assert [mac.glance(chrome) for _ in range(5)] == [Found(True)] * 5 and len(reads) == 2


def test_a_glance_starts_nothing(folders: Folders, monkeypatch: pytest.MonkeyPatch) -> None:
    """It is taken every other second, and the helper of a browser is a program of its own."""

    monkeypatch.setattr(
        native_host, "verify_browser_installation", lambda _: pytest.fail("this starts the helper")
    )
    folders.browser_keeps(entries(OURS))
    assert folders.mac().glance(folders.install("chrome")) == Found(True)


# -- connecting -------------------------------------------------------------


@pytest.mark.parametrize("packaged", [True, False])
def test_a_browser_is_told_where_cortex_is_and_its_owner_gets_the_folder(
    folders: Folders, monkeypatch: pytest.MonkeyPatch, packaged: bool
) -> None:
    """Of the app as it lies in Applications, never of the place it happens to run from."""

    told: list[dict[str, Any]] = []
    monkeypatch.setattr(native_host, "install", lambda **what: told.append(what))
    source = folders.home / "source"
    (source / "apps/browser_extension/build/chrome-mv3-prod").mkdir(parents=True)
    (source / "apps/browser_extension/build/chrome-mv3-prod/manifest.json").write_text("{}")
    monkeypatch.setattr(this_mac, "_SOURCE", source)
    folder = folders.mac(packaged=packaged).connect(folders.install("chrome"))
    assert told == [{
        "project_root": str(folders.cortex) if packaged else None, "target_browsers": ("Google Chrome",),
    }]
    assert folder == (
        folders.cortex / "Contents/Resources/browser_extension_chrome" if packaged
        else source / "apps/browser_extension/build/chrome-mv3-prod"
    )


@pytest.mark.parametrize("error", [RuntimeError("Traceback: no such host"), SystemExit(2), OSError(28)])
def test_a_browser_that_cannot_be_told_says_what_to_do(
    folders: Folders, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    def install(**_: Any) -> None:
        raise error

    monkeypatch.setattr(native_host, "install", install)
    with pytest.raises(CannotConnect, match=r"^Chrome could not be told .* download Cortex again\.$"):
        folders.mac().connect(folders.install("chrome"))


@pytest.mark.parametrize("packaged", [True, False])
def test_after_an_update_the_browsers_are_told_anew_and_nobody_is_asked(
    folders: Folders, monkeypatch: pytest.MonkeyPatch, packaged: bool
) -> None:
    told: list[str | None] = []

    def renew(*, project_root: str | None) -> tuple[str, ...]:
        told.append(project_root)
        return ("Google Chrome",) if len(told) == 1 else ()

    monkeypatch.setattr(native_host, "renew", renew)
    mac = folders.mac(packaged=packaged)
    assert [mac.renew(), mac.renew()] == [True, False]
    assert told == [str(folders.cortex) if packaged else None] * 2


def test_a_copy_that_nothing_can_find_tomorrow_tells_nobody_of_itself(
    folders: Folders, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(native_host, "renew", lambda **_: pytest.fail("it is on the disk image"))
    assert not folders.mac(runs_from="/Volumes/Cortex/Cortex.app/Contents/MacOS/Cortex").renew()


def test_nothing_is_connected_to_a_copy_that_nothing_can_find_tomorrow(
    folders: Folders, ran: list[Any]
) -> None:
    moved = folders.mac(runs_from="/private/var/folders/x/AppTranslocation/1/d/Cortex.app")
    for name in ("chrome", "vscode"):
        with pytest.raises(CannotConnect, match="to the folder Applications") as refused:
            moved.connect(folders.install(name))
        assert str(refused.value) == MISPLACED
    assert ran == []


def test_a_copy_with_a_part_missing_says_so(
    folders: Folders, monkeypatch: pytest.MonkeyPatch, ran: list[Any]
) -> None:
    monkeypatch.setattr(native_host, "install", lambda **_: None)
    resources = folders.cortex / "Contents/Resources"
    (resources / "browser_extension_edge/manifest.json").unlink()
    (resources / f"cortex-somatic-{__version__}.vsix").unlink()
    for name in ("edge", "cursor"):
        with pytest.raises(CannotConnect, match=r"^A part of this copy of Cortex is missing\."):
            folders.mac().connect(folders.install(name))
    assert ran == []


@pytest.mark.parametrize(("name", "target"), [("chrome", "ext"), ("vscode", "vsix")])
def test_a_checkout_that_was_not_built_says_what_builds_it(
    folders: Folders, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, ran: list[Any], name: str, target: str
) -> None:
    """There is nothing to download again. Whoever has a checkout has a terminal."""

    monkeypatch.setattr(native_host, "install", lambda **_: None)
    monkeypatch.setattr(this_mac, "_SOURCE", tmp_path / "checkout")
    with pytest.raises(CannotConnect) as refused:
        folders.mac(packaged=False).connect(folders.install(name))
    assert str(refused.value) == (
        f"It is not built yet. Run “make {target}” in this checkout, then try once more."
    )
    assert f"\n{target}: ##" in (Path(__file__).parents[4] / "Makefile").read_text() and ran == []


def test_an_editor_installs_the_extension_with_its_own_tool(folders: Folders, ran: list[Any]) -> None:
    cursor = folders.install("cursor")
    assert folders.mac().connect(cursor) is None, "nothing is left to do"
    [(command, how)] = ran
    assert command == [
        str(cursor.app / "Contents/Resources/app/bin/cursor"), "--install-extension",
        str(folders.cortex / f"Contents/Resources/cortex-somatic-{__version__}.vsix"), "--force",
    ]
    assert how["check"] and 10 <= how["timeout"] <= 120


@pytest.mark.parametrize(("error", "said"), [
    (subprocess.TimeoutExpired("code", 60), "VS Code did not finish within a minute. Quit it, then try again."),
    (
        subprocess.CalledProcessError(1, "code", stderr="Error: EACCES"),
        "VS Code did not take the extension. Quit VS Code, then try again.",
    ),
    (OSError("cannot run"), "VS Code did not take the extension. Quit VS Code, then try again."),
])
def test_an_editor_that_refuses_says_what_to_do(
    folders: Folders, monkeypatch: pytest.MonkeyPatch, error: Exception, said: str
) -> None:
    def run(*_: Any, **__: Any) -> None:
        raise error

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(CannotConnect) as refused:
        folders.mac().connect(folders.install("vscode"))
    assert str(refused.value) == said


def test_an_editor_without_its_tool_says_so(folders: Folders, ran: list[Any]) -> None:
    code = folders.install("vscode")
    (code.app / "Contents/Resources/app/bin/code").unlink()
    with pytest.raises(CannotConnect, match="Install VS Code again, then try once more"):
        folders.mac().connect(code)
    assert ran == []


def test_the_page_about_extensions_opens_in_its_own_browser(
    folders: Folders, monkeypatch: pytest.MonkeyPatch, ran: list[Any]
) -> None:
    edge = folders.install("edge")
    assert folders.mac().open_page(edge)
    [(command, how)] = ran
    assert command == ["/usr/bin/open", "-a", str(edge.app), "edge://extensions"]
    assert how["check"] and how["timeout"] <= 10

    def run(*_: Any, **__: Any) -> None:
        raise subprocess.CalledProcessError(1, "open")

    monkeypatch.setattr(subprocess, "run", run)
    assert not folders.mac().open_page(edge)
