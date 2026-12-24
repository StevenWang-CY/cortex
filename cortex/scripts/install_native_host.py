#!/usr/bin/env python3
"""Tells the browsers of this Mac where Cortex is.

A browser starts a program for an extension only if a small file in its own folder, a manifest,
names both of them. The app brings that program, the native host, as an executable of its own. A
checkout runs ``native_host.py`` through a copy whose first line names the Python of the checkout,
because a browser knows no ``PATH`` worth looking in.

Nobody but our extension is named there: the host hands over the key of this Mac. And a manifest
that is there proves nothing, so the host is started as the browser would start it, and has to
answer. What an earlier version has told a browser is told anew after an update, by :func:`renew`.

Usage: ``python -m cortex.scripts.install_native_host``. A browser reads the manifest when it
starts, so quit it with Cmd+Q afterwards, and open it again.
"""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from cortex.libs.auth import load_token_or_none
from cortex.libs.utils.daemon_process import APP

HOST_NAME = "com.cortex.launcher"
FIXED_EXTENSION_ID = "khbaagicippibonmgcnhpbagjloilknd"
"""Chrome makes it from the key in the manifest of the extension, so it is the same everywhere."""
PACKAGED_HOST_EXECUTABLE = "CortexNativeHost"

_SUPPORT = Path.home() / "Library" / "Application Support"
DEVELOPMENT_HOST_DIR = str(_SUPPORT / "Cortex" / "NativeMessaging")
_COPY = "native_host.py"
BROWSER_PROFILES = {
    "Google Chrome": str(_SUPPORT / "Google" / "Chrome"),
    "Microsoft Edge": str(_SUPPORT / "Microsoft Edge"),
    "Chromium": str(_SUPPORT / "Chromium"),
    "Brave": str(_SUPPORT / "BraveSoftware" / "Brave-Browser"),
    "Vivaldi": str(_SUPPORT / "Vivaldi"),
    "Arc": str(_SUPPORT / "Arc" / "User Data"),
    "Opera": str(_SUPPORT / "com.operasoftware.Opera"),
}
"""Where each browser keeps its profiles, by the name its maker gives it."""
_SHORT = {"chrome": "Google Chrome", "edge": "Microsoft Edge"}

ORIGIN = f"chrome-extension://{FIXED_EXTENSION_ID}/"
PATIENCE = 8.0
"""Seconds for the first answer of the host."""


@dataclass(frozen=True, slots=True)
class NativeHostVerification:
    """Whether a browser can start the host. If not, ``error`` says why."""

    browser: str
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error


# -- the host ----------------------------------------------------------------


def _prepare_host(app: Path | None) -> Path:
    """Have the host where a browser can start it: in the app, or beside the settings."""

    if app is not None:
        host = _in(app)
        if not host.is_file() or not os.access(host, os.X_OK):
            raise RuntimeError(f"{PACKAGED_HOST_EXECUTABLE} is missing in {app.name}")
    else:
        host = _copy()
        _write(host, _source(), mode=0o755)
    _probe(host)
    return host


def _in(app: Path) -> Path:
    return app / "Contents" / "MacOS" / PACKAGED_HOST_EXECUTABLE


def _copy() -> Path:
    return Path(DEVELOPMENT_HOST_DIR) / _COPY


def _source() -> str:
    """The host of this checkout, with the Python that has its package in the first line."""

    _, _, below = Path(__file__).with_name(_COPY).read_text(encoding="utf-8").partition("\n")
    return f"#!{_python()}\n{below}"


def _python() -> str:
    """The Python of this checkout. The one that runs this may be another one, and then it does
    not have the package."""

    chosen = os.environ.get("CORTEX_NATIVE_HOST_PYTHON")
    own = Path(__file__).resolve().parents[1] / ".venv" / "bin" / "python"
    for python in (chosen, str(own)):
        if python and os.path.isfile(python) and os.access(python, os.X_OK):
            return os.path.abspath(python)
    return os.path.abspath(sys.executable)


def _probe(host: Path) -> None:
    """Ask the host for the key, as a browser does before anything else. That starts nothing. The
    answer has to be the key that is read here, too: a host of an earlier version runs as well, and
    has none for an extension of today.

    Raises ``RuntimeError`` with the reason if it does not answer as it should.
    """

    question = json.dumps({"command": "get_key"}).encode()
    try:
        done = subprocess.run(
            [str(host), ORIGIN], input=struct.pack("<I", len(question)) + question,
            capture_output=True, timeout=PATIENCE, check=False,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError(f"the native host cannot be started: {type(error).__name__}") from error
    try:
        (length,) = struct.unpack("<I", done.stdout[:4])
        answer = json.loads(done.stdout[4:])
        understood = (
            done.returncode == 0
            and length == len(done.stdout) - 4
            and answer["command"] == "get_key"
            and answer["key"] == load_token_or_none()
        )
    except (struct.error, ValueError, LookupError, TypeError):
        understood = False
    if not understood:
        said = done.stderr.decode("utf-8", "replace").strip()[-1000:]
        raise RuntimeError(f"the native host does not answer as it should. {said}".strip())


# -- the manifests -----------------------------------------------------------


def _browser(name: str) -> str:
    full = _SHORT.get(name.strip().lower(), name.strip())
    if full not in BROWSER_PROFILES:
        raise ValueError(f"nobody knows a browser {name!r}")
    return full


def _manifest_path(browser: str) -> Path:
    folder = Path(BROWSER_PROFILES[_browser(browser)])
    return folder / "NativeMessagingHosts" / f"{HOST_NAME}.json"


def _write(path: Path, text: str, *, mode: int) -> None:
    """In one piece, so that a browser never reads half of it."""

    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(text)
        os.chmod(name, mode)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def verify_browser_installation(
    browser: str, *, expected_host_path: str | Path | None = None
) -> NativeHostVerification:
    """Whether this browser would reach Cortex, tried out as it would do it.

    Whatever else the manifest names is not started, and not taken for ours: only the host of the
    app and that of a checkout are, or ``expected_host_path`` instead of them.
    """

    name = _browser(browser)
    ours = [_in(Path(APP)), _copy()] if expected_host_path is None else [Path(expected_host_path)]
    try:
        manifest = _told(name)
        host = next(host for host in ours if _names(manifest, host))
    except FileNotFoundError:
        return NativeHostVerification(name, "nobody has told this browser where Cortex is")
    except (OSError, ValueError, StopIteration):
        return NativeHostVerification(name, "this browser was told something else")
    try:
        _probe(host)
    except RuntimeError as error:
        return NativeHostVerification(name, str(error))
    return NativeHostVerification(name)


def _told(browser: str) -> dict[str, object]:
    """What stands in its manifest. Raises ``OSError`` or ``ValueError`` if nobody can read it."""

    said = json.loads(_manifest_path(browser).read_text(encoding="utf-8"))
    if not isinstance(said, dict):
        raise ValueError("no manifest")
    return said


def _names(manifest: dict[str, object], host: Path) -> bool:
    """This host, for our extension alone. How it is described does not matter."""

    wanted = _manifest(host)
    return all(manifest.get(part) == wanted[part] for part in wanted if part != "description")


def _manifest(host: Path) -> dict[str, object]:
    return {
        "name": HOST_NAME,
        "description": "Starts and stops Cortex for its extension",
        "path": str(host),
        "type": "stdio",
        "allowed_origins": [ORIGIN],
    }


def install(
    *, project_root: str | None = None, target_browsers: Iterable[str] | None = None
) -> bool:
    """Tell the browsers where Cortex is. Says whether there was one.

    ``project_root`` is the app, where macOS will find it tomorrow. Without it, this checkout is
    meant. ``target_browsers`` are told also if they were never started before. Otherwise it is
    every browser that has a folder. Raises ``RuntimeError``, and tells nobody anything, if the
    host does not answer.
    """

    host = _prepare_host(Path(project_root) if project_root else None)
    wanted = (
        [name for name, folder in BROWSER_PROFILES.items() if os.path.isdir(folder)]
        if target_browsers is None
        else sorted({_browser(name) for name in target_browsers})
    )
    for name in wanted:
        _write(_manifest_path(name), json.dumps(_manifest(host), indent=2) + "\n", mode=0o644)
        print(f"{name} knows where Cortex is.")
    return bool(wanted)


def renew(*, project_root: str | None = None) -> tuple[str, ...]:
    """After an update: whatever an earlier version has told a browser is told anew. The app may have
    been elsewhere then, its host may be an old one, and that one may let other extensions ask it too.

    Nobody is asked, because somebody has connected that browser before. One that was never told is
    not told now, and what is right already starts nothing. The app leaves a checkout alone whose host
    works, and a checkout renews only the copy that it has made itself. Returns whom it has told.
    Raises as :func:`install` does.
    """

    app = Path(project_root) if project_root else None
    outdated = tuple(name for name in BROWSER_PROFILES if _is_outdated(name, app))
    if outdated:
        install(project_root=project_root, target_browsers=outdated)
    return outdated


def _is_outdated(browser: str, app: Path | None) -> bool:
    """It was told of a Cortex, and not of the one there is now."""

    try:
        manifest = _told(browser)
    except (OSError, ValueError):
        return False
    host = Path(str(manifest.get("path")))
    if manifest.get("name") != HOST_NAME or host.name not in (PACKAGED_HOST_EXECUTABLE, _COPY):
        return False
    if app is None:
        return host == _copy() and _is_an_old_copy(host)
    if host == _copy():
        return not verify_browser_installation(browser).ok
    return host.name == PACKAGED_HOST_EXECUTABLE and not _names(manifest, _in(app))


def _is_an_old_copy(host: Path) -> bool:
    """Of this very checkout: its Python stands in the first line, and below it something else."""

    try:
        there, now = host.read_text(encoding="utf-8"), _source()
    except (OSError, ValueError):
        return False
    return there != now and there.partition("\n")[0] == now.partition("\n")[0]


def main() -> int:
    if not install():
        print("There is no browser here that Cortex knows.", file=sys.stderr)
        return 1
    print("Quit the browser with Cmd+Q and open it again, so that it reads this.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
