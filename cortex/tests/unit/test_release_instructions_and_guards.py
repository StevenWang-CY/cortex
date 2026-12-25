"""Release-time guards that have to hold outside a release.

An app without its icon must not be built, and the command that the release tells
people to check their download with has to succeed on a correct download.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_BUILD_SCRIPT = _ROOT / "cortex" / "scripts" / "build_macos_app.sh"

_GUARD_BEGIN = "# cortex:icon-guard:begin"
_GUARD_END = "# cortex:icon-guard:end"


def _icon_guard_source() -> str:
    """The guard as it is written in the build script, not a copy of it."""
    text = _BUILD_SCRIPT.read_text()
    assert _GUARD_BEGIN in text and _GUARD_END in text, (
        "the icon guard markers are gone from build_macos_app.sh; this test "
        "executes the real guard text and cannot find it"
    )
    start = text.index(_GUARD_BEGIN) + len(_GUARD_BEGIN)
    return text[start : text.index(_GUARD_END)]


def _run_guard(icns: Path) -> int:
    script = f'set -u\nICON_ICNS="{icns}"\n{_icon_guard_source()}'
    return subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, check=False,
    ).returncode


def test_the_build_script_exists() -> None:
    assert _BUILD_SCRIPT.is_file()


def test_bash_still_parses_the_build_script() -> None:
    completed = subprocess.run(
        ["bash", "-n", str(_BUILD_SCRIPT)],
        capture_output=True, text=True, check=False,
    )
    assert completed.returncode == 0, completed.stderr


def test_only_a_real_icon_passes(tmp_path: Path) -> None:
    icon = tmp_path / "AppIcon.icns"
    assert _run_guard(icon) == 1, "there is none"
    icon.write_bytes(b"")
    assert _run_guard(icon) == 1, "it is empty"
    icon.write_bytes(b"icns\x00\x00\x01\x00")
    assert _run_guard(icon) == 0


# ── build-release:372 ───────────────────────────────────────────────────


def _published_checksum_command(manifest_name: str) -> str:
    """The checksum command exactly as the public release body states it."""
    from cortex.scripts.validate_release_records import render_assurance_notes

    notes = render_assurance_notes({
        "assurance_tier": "self-attested",
        "hardware_verified_architectures": [],
        "ci_only_architectures": [],
        "hosts": {},
        "cases_not_run": {},
    })
    assert "shasum -a 256" in notes
    # Pulled out of the rendered text rather than restated, so the test
    # cannot drift from what downloaders are actually told to run.
    command = next(
        segment
        for segment in notes.replace("`", "\n").splitlines()
        if segment.startswith("shasum -a 256")
    )
    return command.replace("SHA256SUMS-<arch>", manifest_name)


def test_the_published_checksum_command_succeeds_on_a_dmg_only_download(
    tmp_path: Path,
) -> None:
    """Run the exact command from the release body against a real manifest.

    ``generate_release_evidence`` writes a line for every file it discovered
    in the evidence directory, and those files are published only inside the
    separate evidence ZIP. The release body used to say
    ``shasum -a 256 -c SHA256SUMS-<arch>`` with no qualification, so a reader
    who downloaded the DMG and the checksum file — the natural reading — got
    a "No such file or directory" per evidence file and a non-zero exit on a
    perfectly good download.
    """
    dmg = tmp_path / "Cortex-0.5.0-macos-arm64.dmg"
    dmg.write_bytes(b"not really a disk image")
    digest = subprocess.run(
        ["shasum", "-a", "256", dmg.name],
        cwd=tmp_path, capture_output=True, text=True, check=True,
    ).stdout
    manifest = tmp_path / "SHA256SUMS-arm64"
    manifest.write_text(
        digest
        # The rest of the evidence bundle, which ships inside the ZIP.
        + "0" * 64 + "  cortex-app.spdx.json\n"
        + "0" * 64 + "  python-lock.cdx.json\n"
        + "0" * 64 + "  release-verification.json\n"
        + "0" * 64 + "  release-metadata.json\n"
    )

    command = _published_checksum_command(manifest.name)

    completed = subprocess.run(
        ["bash", "-c", command], cwd=tmp_path,
        capture_output=True, text=True, check=False,
    )
    assert completed.returncode == 0, (
        "the command published to downloaders fails on a correct DMG-only "
        f"download:\n{completed.stdout}{completed.stderr}"
    )
    assert dmg.name in completed.stdout


def test_the_published_checksum_command_still_fails_on_a_bad_download(
    tmp_path: Path,
) -> None:
    """Tolerating absent evidence files must not tolerate a corrupt DMG."""
    dmg = tmp_path / "Cortex-0.5.0-macos-arm64.dmg"
    dmg.write_bytes(b"tampered")
    manifest = tmp_path / "SHA256SUMS-arm64"
    manifest.write_text(
        "0" * 64 + f"  {dmg.name}\n" + "0" * 64 + "  cortex-app.spdx.json\n"
    )

    command = _published_checksum_command(manifest.name)

    assert subprocess.run(
        ["bash", "-c", command], cwd=tmp_path,
        capture_output=True, text=True, check=False,
    ).returncode != 0


def test_the_published_checksum_command_fails_when_the_dmg_is_absent(
    tmp_path: Path,
) -> None:
    """Nothing to check is a failure, not a pass.

    This is what makes tolerating missing files safe: a mistyped or
    unmoved DMG cannot be mistaken for a verified one.
    """
    manifest = tmp_path / "SHA256SUMS-arm64"
    manifest.write_text("0" * 64 + "  cortex-app.spdx.json\n")

    command = _published_checksum_command(manifest.name)

    assert subprocess.run(
        ["bash", "-c", command], cwd=tmp_path,
        capture_output=True, text=True, check=False,
    ).returncode != 0
