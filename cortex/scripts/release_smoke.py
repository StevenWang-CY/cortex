"""Fast, side-effect-free verification of source or frozen release resources."""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from cortex import __version__

_SOURCE_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class ReleaseSmokeReport:
    schema_version: str
    cortex_version: str
    frozen: bool
    resource_root: str
    checks: dict[str, str]


def resource_root() -> tuple[Path, bool]:
    """Return PyInstaller's resource root or the source checkout root."""

    frozen = bool(getattr(sys, "frozen", False))
    if frozen:
        raw = getattr(sys, "_MEIPASS", None)
        if not isinstance(raw, str) or not raw:
            raise RuntimeError("frozen process has no _MEIPASS resource root")
        return Path(raw), True
    return _SOURCE_ROOT, False


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def inspect_release_resources(root: Path, *, frozen: bool) -> ReleaseSmokeReport:
    """Verify resources, and build everything that runs without starting any of it."""

    if frozen:
        expected_files = {
            "defaults": root / "cortex/libs/config/defaults.yaml",
            "migration_0001": root / "cortex/storage/migrations/0001_initial.sql",
            "migration_0002": root / "cortex/storage/migrations/0002.sql",
            "migration_0003": root / "cortex/storage/migrations/0003.sql",
            "migration_0004": root / "cortex/storage/migrations/0004.sql",
            "migration_0005": root / "cortex/storage/migrations/0005.sql",
            "migration_0006": root / "cortex/storage/migrations/0006.sql",
            "font_voice": root / "cortex/assets/fonts/YsabeauOffice[wght].ttf",
            "font_license": root / "cortex/assets/fonts/OFL.txt",
            "license": root / "LICENSE",
            "notice": root / "NOTICE",
            "notices": root / "NOTICES.txt",
            "menu_icon": root / "cortex/assets/icons/menuTemplate.png",
            "menu_icon_paused": root / "cortex/assets/icons/pausedTemplate@2x.png",
        }
        expected_directories = {
            "browser_chrome": root / "browser_extension_chrome",
            "browser_edge": root / "browser_extension_edge",
        }
        vsix_matches = tuple(root.glob(f"cortex-somatic-{__version__}.vsix"))
    else:
        project = root / "cortex"
        expected_files = {
            "defaults": project / "libs/config/defaults.yaml",
            "migration_0001": project / "storage/migrations/0001_initial.sql",
            "migration_0002": project / "storage/migrations/0002.sql",
            "migration_0003": project / "storage/migrations/0003.sql",
            "migration_0004": project / "storage/migrations/0004.sql",
            "migration_0005": project / "storage/migrations/0005.sql",
            "migration_0006": project / "storage/migrations/0006.sql",
            "native_host": project / "scripts/native_host.py",
            "native_host_installer": project / "scripts/install_native_host.py",
            "font_voice": project / "assets/fonts/YsabeauOffice[wght].ttf",
            "font_license": project / "assets/fonts/OFL.txt",
            "menu_icon": project / "assets/icons/menuTemplate.png",
            "menu_icon_paused": project / "assets/icons/pausedTemplate@2x.png",
        }
        expected_directories = {
            "browser_source": project / "apps/browser_extension",
            "vscode_source": project / "apps/vscode_extension",
        }
        vsix_matches = ()

    checks: dict[str, str] = {}
    for name, path in expected_files.items():
        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"required release resource is missing or empty: {path}")
        checks[name] = _sha256(path)
    for name, path in expected_directories.items():
        if not path.is_dir() or not any(path.iterdir()):
            raise RuntimeError(f"required release resource directory is empty: {path}")
        checks[name] = "present"
    if frozen:
        if len(vsix_matches) != 1 or vsix_matches[0].stat().st_size == 0:
            raise RuntimeError(f"expected exactly one non-empty cortex-somatic-{__version__}.vsix")
        checks["vscode_vsix"] = _sha256(vsix_matches[0])
        # A key in it would be everybody's, and a setting in it nobody's.
        if packed := [path.name for path in root.glob(".env*")]:
            raise RuntimeError(f"the app must not bring settings of its own: {', '.join(packed)}")

    # Data files say nothing about the code that was packed. To build the daemon needs all of
    # it, and opens nothing: no camera, no database and no port. That it also runs is what
    # verify_macos_release finds out.
    from cortex.libs.config.settings import CortexConfig
    from cortex.services.runtime_daemon import CortexDaemon

    CortexDaemon(CortexConfig())
    checks["daemon"] = "constructed"

    # It leaves out what is loaded only once this Mac is linked. Whatever of that was not packed
    # would be missed when somebody has just shown a code.
    from ssl import PROTOCOL_TLS_CLIENT

    from truststore import SSLContext

    from cortex.link.envelope import Identity

    SSLContext(PROTOCOL_TLS_CLIENT)
    Identity.create()
    checks["link"] = "loaded"
    return ReleaseSmokeReport(
        schema_version="1.0",
        cortex_version=__version__,
        frozen=frozen,
        resource_root=str(root),
        checks=checks,
    )


def run_release_smoke() -> ReleaseSmokeReport:
    root, frozen = resource_root()
    return inspect_release_resources(root, frozen=frozen)


def main() -> int:
    try:
        report = run_release_smoke()
    except (OSError, RuntimeError, ValueError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}))
        return 1
    print(json.dumps({"status": "passed", **asdict(report)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
