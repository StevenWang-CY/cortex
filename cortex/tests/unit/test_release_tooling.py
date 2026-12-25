"""Release evidence and frozen-resource contract tests."""

from __future__ import annotations

import json
import plistlib
import re
import struct
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator, FormatChecker

from cortex import __version__
from cortex.scripts import arrange_disk_image
from cortex.scripts.create_macos_dmg import DmgCreationError, create_macos_dmg
from cortex.scripts.generate_release_evidence import (
    ReleaseEvidenceError,
    _command,
    generate,
    sha256_file,
)
from cortex.scripts.release_smoke import inspect_release_resources
from cortex.scripts.select_notary_auth import (
    API_KEY_VARIABLES,
    APPLE_ID_VARIABLES,
    NotaryAuthConfigurationError,
    select_notary_auth_mode,
)
from cortex.scripts.validate_release_records import (
    CORE_CASE_IDS,
    REQUIRED_CASE_IDS,
    ReleaseRecordError,
    render_assurance_notes,
    validate_release_records,
)
from cortex.scripts.verify_macos_release import (
    ReleaseVerificationError,
    _default_personal_roots,
    _detach_mounted_dmg,
    _mounted_app_signature_verification,
    _notarized_container_verification_commands,
    _probe_native_host_executable,
    _remove_detached_mountpoint,
    _scan_forbidden,
    _uses_of_the_camera,
    _verify_gui_info_plist,
    _verify_installer_layout,
    _verify_size,
)
from cortex.scripts.verify_repository_contracts import (
    _dependency_audit_calls_missing_summary,
)
from cortex.services.camera.session import OPEN_FOR, UNUSABLE

_ROOT = Path(__file__).resolve().parents[3]


def _credential_environment(names: tuple[str, ...]) -> dict[str, str]:
    return {name: f"fixture-for-{name.lower()}" for name in names}


def test_the_check_of_a_finished_app_notices_every_use_of_the_camera() -> None:
    log = "\n".join((OPEN_FOR % 12.3, UNUSABLE % "PermissionError"))
    assert _uses_of_the_camera(log) == ["The camera was open for ", "The camera could not be used: "]
    assert _uses_of_the_camera("The camera stays closed: Cortex is paused.") == []


def test_notary_auth_selector_accepts_each_complete_mode() -> None:
    assert select_notary_auth_mode(_credential_environment(API_KEY_VARIABLES)) == "api-key"
    assert select_notary_auth_mode(_credential_environment(APPLE_ID_VARIABLES)) == "apple-id"


@pytest.mark.parametrize("group", [API_KEY_VARIABLES, APPLE_ID_VARIABLES])
def test_notary_auth_selector_rejects_every_partial_mode(group: tuple[str, ...]) -> None:
    for omitted in group:
        environment = _credential_environment(group)
        environment.pop(omitted)
        with pytest.raises(NotaryAuthConfigurationError, match=omitted):
            select_notary_auth_mode(environment)


def test_notary_auth_selector_rejects_missing_or_mixed_modes() -> None:
    with pytest.raises(NotaryAuthConfigurationError, match="missing notarization"):
        select_notary_auth_mode({})

    both = _credential_environment((*API_KEY_VARIABLES, *APPLE_ID_VARIABLES))
    with pytest.raises(NotaryAuthConfigurationError, match="exactly one"):
        select_notary_auth_mode(both)


def test_release_workflow_wires_both_notary_modes_through_selector() -> None:
    workflow = (_ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    for variable in (*API_KEY_VARIABLES, *APPLE_ID_VARIABLES):
        assert f"{variable}: ${{{{ secrets.{variable} }}}}" in workflow
    assert "-m cortex.scripts.select_notary_auth" in workflow
    assert '--key "${NOTARY_KEY_PATH}"' in workflow
    assert '--apple-id "${APPLE_ID_USERNAME}"' in workflow
    assert '--password "${APPLE_ID_APP_PASSWORD}"' in workflow
    assert '--team-id "${APPLE_TEAM_ID}"' in workflow


def test_release_workflow_stages_versioned_changelog_notes() -> None:
    workflow = (_ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    assert 'HEADING="## [${RELEASE_TAG}]"' in workflow
    assert "body_path: ${{ env.CORTEX_RELEASE_NOTES }}" in workflow
    assert "generate_release_notes: false" in workflow


def test_generated_release_tag_example_tracks_the_canonical_version() -> None:
    from cortex.scripts.sync_config_docs import OPERATIONAL_VARIABLES

    release_tag = next(
        variable
        for variable in OPERATIONAL_VARIABLES
        if variable.name == "CORTEX_RELEASE_TAG"
    )
    assert release_tag.example == f"v{__version__}"


def test_release_tag_gate_rechecks_all_shipped_client_surfaces() -> None:
    workflow = (_ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")

    assert "git merge-base --is-ancestor HEAD origin/main" in workflow
    for script in ("check", "test", "build"):
        assert f"pnpm --dir cortex/apps/browser_extension {script}\n" in workflow
    assert "npm --prefix cortex/apps/vscode_extension test" in workflow
    assert "npm --prefix cortex/apps/vscode_extension run package:vsix" in workflow
    verifier_segments = workflow.split("verify_dependency_audit.py")[1:]
    assert len(verifier_segments) >= 3
    assert all("--summary-out" in segment for segment in verifier_segments)


def test_dependency_audit_workflow_contract_identifies_the_exact_missing_call() -> None:
    run_block = """
    python verify_dependency_audit.py --ecosystem pip --summary-out pip.json
    python verify_dependency_audit.py --ecosystem pnpm
    python verify_dependency_audit.py --ecosystem npm --summary-out npm.json
    """

    assert _dependency_audit_calls_missing_summary(run_block) == (2,)


def test_release_workflow_attests_every_standalone_checksum_manifest() -> None:
    release_workflow = (_ROOT / ".github/workflows/release.yml").read_text(
        encoding="utf-8"
    )
    publish_workflow = (_ROOT / ".github/workflows/publish-release.yml").read_text(
        encoding="utf-8"
    )

    assert (
        "subject-path: dist/evidence-${{ matrix.arch }}/SHA256SUMS-${{ matrix.arch }}"
        in release_workflow
    )
    assert "release-assets/SHA256SUMS-arm64" in publish_workflow
    assert "release-assets/SHA256SUMS-x86_64" in publish_workflow
    assert "release-assets/Cortex-*-macos-arm64-evidence.zip" in publish_workflow
    assert "release-assets/Cortex-*-macos-x86_64-evidence.zip" in publish_workflow


def test_macos_builder_preserves_caller_selected_node_before_gui_fallbacks() -> None:
    build_script = (_ROOT / "cortex/scripts/build_macos_app.sh").read_text(encoding="utf-8")
    assert 'export PATH="${PATH}:/opt/homebrew/bin:/usr/local/bin"' in build_script
    assert 'export PATH="/opt/homebrew/bin:/usr/local/bin:${PATH}"' not in build_script


def test_nobody_packs_settings_into_the_app() -> None:
    """They would go before the defaults for everybody, and nobody could see where they come from."""

    for name in ("build_macos_app.sh", "cortex.spec"):
        said = (_ROOT / "cortex/scripts" / name).read_text(encoding="utf-8")
        used = [line for line in said.splitlines() if not line.lstrip().startswith("#")]
        assert not [line for line in used if re.search(r"""["'/ ]\.env\b""", line)]


def test_the_app_asks_for_the_camera_and_a_relay_at_home_and_for_nothing_else() -> None:
    entitlements = plistlib.loads((_ROOT / "cortex/scripts/cortex_entitlements.plist").read_bytes())
    assert entitlements == {"com.apple.security.device.camera": True}
    spec = (_ROOT / "cortex/scripts/cortex.spec").read_text(encoding="utf-8")
    assert re.findall(r"NS\w+UsageDescription", spec) == [
        "NSCameraUsageDescription", "NSLocalNetworkUsageDescription",
    ]  # fmt: skip


def test_macos_builder_signs_and_architecture_checks_native_host() -> None:
    build_script = (_ROOT / "cortex/scripts/build_macos_app.sh").read_text(
        encoding="utf-8"
    )

    assert 'NATIVE_HOST_PATH="${APP_PATH}/Contents/MacOS/CortexNativeHost"' in (
        build_script
    )
    assert 'if [ ! -x "${NATIVE_HOST_PATH}" ]; then' in build_script
    assert 'codesign --force --sign - "${NATIVE_HOST_PATH}"' in build_script
    assert 'codesign --verify --strict --verbose=2 "${NATIVE_HOST_PATH}"' in (
        build_script
    )
    assert 'NATIVE_HOST_ARCHS=$(lipo -archs "${NATIVE_HOST_PATH}")' in build_script
    assert "Production notarized builds cannot skip app executable probes" in (
        build_script
    )


def test_production_signing_reseals_least_privileged_native_host() -> None:
    build_script = (_ROOT / "cortex/scripts/build_macos_app.sh").read_text(
        encoding="utf-8"
    )
    verifier = (_ROOT / "cortex/scripts/verify_macos_release.py").read_text(
        encoding="utf-8"
    )
    production_start = build_script.index("else\n    # Developer ID:")
    production_end = build_script.index("\nfi\n", production_start)
    production_block = build_script[production_start:production_end]

    deep_index = production_block.index("--deep")
    helper_index = production_block.index('"${NATIVE_HOST_PATH}"', deep_index)
    final_outer_index = production_block.rindex('"${APP_PATH}"')

    assert deep_index < helper_index < final_outer_index
    assert "--deep" not in production_block[helper_index:final_outer_index]
    for entitlement in (
        "com.apple.security.device.camera",
        "com.apple.security.device.audio-input",
        "com.apple.security.automation.apple-events",
    ):
        assert entitlement in verifier


def test_production_macos_builder_signs_outer_dmg_before_notarization() -> None:
    build_script = (_ROOT / "cortex/scripts/build_macos_app.sh").read_text(encoding="utf-8")
    integrity_check = 'if ! hdiutil verify "${DMG_PATH}"; then'
    production_guard = 'if [ "${SIGN_IDENTITY}" != "-" ]; then'
    dmg_signature = 'codesign --sign "${SIGN_IDENTITY}" \\'
    secure_timestamp = '--timestamp \\'
    stable_identifier = '--identifier "com.cortex.daemon.dmg" \\'
    signature_check = 'codesign --verify --strict --verbose=2 "${DMG_PATH}"'
    notary_submission = 'notarize_and_staple "${DMG_PATH}" "${DMG_PATH}" "dmg"'

    integrity_index = build_script.index(integrity_check)
    production_guard_index = build_script.index(production_guard, integrity_index)
    signature_index = build_script.index(dmg_signature, production_guard_index)
    verification_index = build_script.index(signature_check, signature_index)
    notary_index = build_script.index(notary_submission, verification_index)

    assert secure_timestamp in build_script[signature_index:verification_index]
    assert stable_identifier in build_script[signature_index:verification_index]
    assert integrity_index < production_guard_index < signature_index
    assert signature_index < verification_index < notary_index


def test_production_macos_builder_staples_the_app_before_imaging_it() -> None:
    """A dragged-out Cortex.app must carry its own notarization ticket.

    Stapling only the disk image leaves the installed bundle dependent on
    Apple's online ticket lookup at first launch. The bundle is therefore
    notarized and stapled before it is copied into the image, and the
    Gatekeeper assessment is recorded only after that staple.
    """

    build_script = (_ROOT / "cortex/scripts/build_macos_app.sh").read_text(encoding="utf-8")
    app_notarization = 'notarize_and_staple "${APP_NOTARY_ZIP}" "${APP_PATH}" "app"'
    staging_copy = 'cp -R "${APP_PATH}" "${DMG_STAGE_DIR}/Cortex.app"'
    stapled_assessment = 'spctl -a -vv --type execute "${APP_PATH}"'
    helper_definition = "notarize_and_staple() {"

    helper_index = build_script.index(helper_definition)
    app_index = build_script.index(app_notarization, helper_index)
    assessment_index = build_script.index(stapled_assessment, app_index)
    staging_index = build_script.index(staging_copy, assessment_index)

    assert helper_index < app_index < assessment_index < staging_index
    assert '--timeout "${CORTEX_NOTARIZE_TIMEOUT:-30m}"' in build_script
    assert 'xcrun stapler staple "${stapled_target}"' in build_script


def test_production_signing_keeps_gui_entitlements_off_nested_code() -> None:
    build_script = (_ROOT / "cortex/scripts/build_macos_app.sh").read_text(encoding="utf-8")
    production_start = build_script.index("else\n    # Developer ID:")
    production_end = build_script.index("\nfi\n", production_start)
    production_block = build_script[production_start:production_end]

    deep_line_end = production_block.index('"${APP_PATH}"', production_block.index("--deep"))
    deep_pass = production_block[production_block.index("--deep") : deep_line_end]
    assert "--entitlements" not in deep_pass
    assert production_block.count("--entitlements") == 1
    assert production_block.count("--timestamp") == 3


def test_macos_builder_never_mixes_stale_evidence_into_a_new_build() -> None:
    build_script = (_ROOT / "cortex/scripts/build_macos_app.sh").read_text(encoding="utf-8")
    assert 'rm -rf "${EVIDENCE_DIR}"' in build_script
    assert "refusing to mix builds" in build_script
    assert build_script.index('rm -rf "${EVIDENCE_DIR}"') < build_script.index('mkdir -p "${EVIDENCE_DIR}"')


def test_macos_builder_owns_drag_to_applications_layout_before_image_creation() -> None:
    build_script = (_ROOT / "cortex/scripts/build_macos_app.sh").read_text(encoding="utf-8")
    staging_copy = 'cp -R "${APP_PATH}" "${DMG_STAGE_DIR}/Cortex.app"'
    applications_link = 'ln -s /Applications "${DMG_STAGE_DIR}/Applications"'
    versioned_volume = 'DMG_VOLUME_NAME="Cortex ${CORTEX_VERSION}"'
    canonical_builder = '"${PYTHON_BIN}" -m cortex.scripts.create_macos_dmg \\'

    volume_index = build_script.index(versioned_volume)
    copy_index = build_script.index(staging_copy)
    link_index = build_script.index(applications_link, copy_index)
    builder_index = build_script.index(canonical_builder, link_index)

    assert volume_index < copy_index < link_index < builder_index
    assert '--volume-name "${DMG_VOLUME_NAME}"' in build_script[builder_index:]
    assert '--source-dir "${DMG_STAGE_DIR}"' in build_script[builder_index:]
    assert '--output "${DMG_PATH}"' in build_script[builder_index:]
    assert '--evidence-dir "${EVIDENCE_DIR}"' in build_script[builder_index:]
    assert "create-dmg" not in build_script
    assert "--app-drop-link" not in build_script


def test_finder_shows_the_app_beside_the_folder_it_belongs_in() -> None:
    """The first window somebody sees of Cortex: two icons, the app at the left."""

    settings = arrange_disk_image.ARRANGED.read_bytes()
    for name, (x, y) in arrange_disk_image.PLACES.items():
        place = struct.pack(">4s4sIII", b"Iloc", b"blob", 16, x, y)
        assert struct.pack(">I", len(name)) + name.encode("utf-16-be") + place in settings
    assert arrange_disk_image.WINDOW.encode() in settings

    build_script = (_ROOT / "cortex/scripts/build_macos_app.sh").read_text(encoding="utf-8")
    copied = build_script.index(f'"${{CORTEX_DIR}}/assets/{arrange_disk_image.ARRANGED.name}" "${{DMG_STAGE_DIR}}/.DS_Store"')
    assert copied < build_script.index("-m cortex.scripts.create_macos_dmg")


def test_macos_dmg_creation_retries_resource_busy_and_keeps_evidence(
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "stage"
    source_dir.mkdir()
    output = tmp_path / "Cortex.dmg"
    evidence_dir = tmp_path / "evidence"
    commands: list[list[str]] = []
    delays: list[float] = []

    def fake_runner(command: list[str]) -> subprocess.CompletedProcess[str]:
        assert not output.exists(), "partial DMG was not removed before retry"
        commands.append(command)
        if len(commands) < 3:
            output.write_bytes(b"partial")
            transcript = (
                "DIHLDiskImageCreate() returned 16\n"
                if len(commands) == 1
                else "hdiutil: create failed - Resource busy\n"
            )
            return subprocess.CompletedProcess(
                command,
                1,
                stdout=transcript,
            )
        output.write_bytes(b"dmg")
        return subprocess.CompletedProcess(command, 0, stdout="created: Cortex.dmg\n")

    attempt = create_macos_dmg(
        volume_name=f"Cortex {__version__}",
        source_dir=source_dir,
        output=output,
        evidence_dir=evidence_dir,
        max_attempts=3,
        retry_delay_seconds=2,
        runner=fake_runner,
        sleeper=delays.append,
    )

    assert attempt == 3
    assert len(commands) == 3
    assert commands[0] == [
        "hdiutil",
        "create",
        "-verbose",
        "-volname",
        f"Cortex {__version__}",
        "-srcfolder",
        str(source_dir),
        "-ov",
        "-format",
        "UDZO",
        str(output),
    ]
    assert delays == [2, 4]
    assert output.read_bytes() == b"dmg"
    assert sorted(path.name for path in evidence_dir.iterdir()) == [
        "hdiutil-create-attempt-1.txt",
        "hdiutil-create-attempt-2.txt",
        "hdiutil-create-attempt-3.txt",
    ]


def test_macos_dmg_creation_does_not_retry_non_transient_failure(
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "stage"
    source_dir.mkdir()
    output = tmp_path / "Cortex.dmg"
    calls = 0

    def fake_runner(command: list[str]) -> subprocess.CompletedProcess[str]:
        nonlocal calls
        calls += 1
        output.write_bytes(b"partial")
        return subprocess.CompletedProcess(
            command,
            1,
            stdout=(
                "DIHLDiskImageCreate() returned 2\n"
                "hdiutil: create failed - localized missing-file error\n"
            ),
        )

    with pytest.raises(DmgCreationError, match="non-transient exit 1"):
        create_macos_dmg(
            volume_name=f"Cortex {__version__}",
            source_dir=source_dir,
            output=output,
            evidence_dir=tmp_path / "evidence",
            runner=fake_runner,
            sleeper=lambda _delay: pytest.fail("non-transient failure retried"),
        )

    assert calls == 1
    assert not output.exists()


def test_macos_dmg_creation_fails_after_bounded_busy_retries(tmp_path: Path) -> None:
    source_dir = tmp_path / "stage"
    source_dir.mkdir()
    output = tmp_path / "Cortex.dmg"
    calls = 0

    def fake_runner(command: list[str]) -> subprocess.CompletedProcess[str]:
        nonlocal calls
        calls += 1
        output.write_bytes(b"partial")
        return subprocess.CompletedProcess(command, 1, stdout="Resource busy\n")

    with pytest.raises(DmgCreationError, match="remained busy after 2 attempts"):
        create_macos_dmg(
            volume_name=f"Cortex {__version__}",
            source_dir=source_dir,
            output=output,
            evidence_dir=tmp_path / "evidence",
            max_attempts=2,
            retry_delay_seconds=0,
            runner=fake_runner,
            sleeper=lambda _delay: None,
        )

    assert calls == 2
    assert not output.exists()


@pytest.mark.parametrize(("status", "ends"), [("Accepted", 0), ("Invalid", 1)])
def test_what_apple_says_is_heard_to_the_end(tmp_path: Path, status: str, ends: int) -> None:
    """If it refuses, its log says why, and the build passes that on."""

    script = (_ROOT / "cortex/scripts/build_macos_app.sh").read_text(encoding="utf-8")
    begin = script.index("notarize_and_staple() {")
    function = script[begin:script.index("\n}\n", begin) + 3]
    apple = tmp_path / "xcrun"
    apple.write_text(f"""#!/bin/bash
echo "$1 $2" >> "$EVIDENCE_DIR/asked"
[ "$2" = submit ] && echo '{{"id": "4711", "status": "{status}"}}'
[ "$2" = log ] && echo '{{"issues": [{{"path": "Cortex.app", "message": "No secure timestamp."}}]}}'
exit 0
""")
    apple.chmod(0o755)
    done = subprocess.run(
        ["/bin/bash", "-euo", "pipefail", "-c", f"{function}\nnotarize_and_staple a.zip Cortex.app app"],
        capture_output=True, text=True, timeout=30, check=False,
        env={"PATH": f"{tmp_path}:/usr/bin:/bin", "EVIDENCE_DIR": str(tmp_path),
             "PYTHON_BIN": sys.executable, "CORTEX_NOTARIZE_PROFILE": "somebody"},
    )  # fmt: skip
    asked = (tmp_path / "asked").read_text().split("\n")
    assert done.returncode == ends, done.stderr
    assert ("stapler staple" in asked) is (ends == 0)
    assert ("Cortex.app: No secure timestamp." in done.stderr) is (ends == 1)


def test_notarized_dmg_verification_requires_signature_ticket_and_gatekeeper() -> None:
    artifact = Path(f"/tmp/Cortex-{__version__}-macos-arm64.dmg")

    assert _notarized_container_verification_commands(artifact) == (
        ["codesign", "--verify", "--strict", "--verbose=2", str(artifact)],
        ["codesign", "-dv", "--verbose=4", str(artifact)],
        ["xcrun", "stapler", "validate", str(artifact)],
        [
            "spctl",
            "-a",
            "-vv",
            "--type",
            "open",
            "--context",
            "context:primary-signature",
            str(artifact),
        ],
    )


def test_mounted_app_deep_signature_verification_has_bounded_intel_budget() -> None:
    app = Path("/tmp/Cortex.app")

    assert _mounted_app_signature_verification(app) == (
        ["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app)],
        300.0,
    )


def test_an_app_that_has_grown_is_refused(tmp_path: Path) -> None:
    app = tmp_path / "Cortex.app"
    app.mkdir()
    with (app / "library").open("wb") as library:
        library.truncate(100 * 1024 * 1024)
    (app / "the same again").symlink_to(app / "library")
    assert _verify_size(app) == 100 * 1024 * 1024
    with (app / "nobody needs this").open("wb") as library:
        library.truncate(50 * 1024 * 1024)
    with pytest.raises(ReleaseVerificationError, match="the app takes 150 MB"):
        _verify_size(app)


def test_installer_layout_requires_applications_symlink(tmp_path: Path) -> None:
    applications_link = tmp_path / "Applications"
    applications_link.symlink_to("/Applications")

    assert _verify_installer_layout(tmp_path) == {"applications_link": "/Applications"}


@pytest.mark.parametrize(
    ("kind", "message"),
    (
        ("missing", "required Applications symlink"),
        ("directory", "required Applications symlink"),
        ("wrong-target", "expected '/Applications'"),
    ),
)
def test_installer_layout_rejects_incomplete_or_misdirected_drag_target(
    tmp_path: Path,
    kind: str,
    message: str,
) -> None:
    applications_link = tmp_path / "Applications"
    if kind == "directory":
        applications_link.mkdir()
    elif kind == "wrong-target":
        applications_link.symlink_to("/System/Applications")

    with pytest.raises(ReleaseVerificationError, match=message):
        _verify_installer_layout(tmp_path)


def test_read_only_dmg_detach_retries_then_forces_without_recursive_cleanup(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from cortex.scripts import verify_macos_release as verifier

    mount = tmp_path / "mounted-image"
    mount.mkdir()
    responses = iter(
        (
            {"returncode": 16, "stdout": "", "stderr": "Resource busy"},
            {"returncode": 16, "stdout": "", "stderr": "Resource busy"},
            {"returncode": 0, "stdout": "detached", "stderr": ""},
        )
    )
    commands: list[list[str]] = []

    def fake_run(command: list[str], **_kwargs: Any) -> dict[str, Any]:
        commands.append(command)
        return next(responses)

    monkeypatch.setattr(verifier, "_run", fake_run)
    monkeypatch.setattr(verifier.os.path, "ismount", lambda _path: True)

    results = _detach_mounted_dmg(mount, normal_attempts=2, retry_delay_seconds=0)

    assert [result["returncode"] for result in results] == [16, 16, 0]
    assert commands == [
        ["hdiutil", "detach", str(mount)],
        ["hdiutil", "detach", str(mount)],
        ["hdiutil", "detach", "-force", str(mount)],
    ]


def test_read_only_dmg_detach_accepts_nonzero_exit_after_volume_disappears(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from cortex.scripts import verify_macos_release as verifier

    mount = tmp_path / "mounted-image"
    mount.mkdir()
    commands: list[list[str]] = []

    def fake_run(command: list[str], **_kwargs: Any) -> dict[str, Any]:
        commands.append(command)
        return {"returncode": 16, "stdout": "", "stderr": "not mounted"}

    monkeypatch.setattr(verifier, "_run", fake_run)
    monkeypatch.setattr(verifier.os.path, "ismount", lambda _path: False)

    results = _detach_mounted_dmg(mount, retry_delay_seconds=0)

    assert [result["returncode"] for result in results] == [16]
    assert commands == [["hdiutil", "detach", str(mount)]]


def test_read_only_dmg_detach_fails_closed_when_force_cannot_unmount(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from cortex.scripts import verify_macos_release as verifier

    mount = tmp_path / "mounted-image"
    mount.mkdir()
    commands: list[list[str]] = []

    def fake_run(command: list[str], **_kwargs: Any) -> dict[str, Any]:
        commands.append(command)
        return {"returncode": 16, "stdout": "", "stderr": "Resource busy"}

    monkeypatch.setattr(verifier, "_run", fake_run)
    monkeypatch.setattr(verifier.os.path, "ismount", lambda _path: True)

    with pytest.raises(ReleaseVerificationError, match="one forced attempt"):
        _detach_mounted_dmg(mount, normal_attempts=1, retry_delay_seconds=0)

    assert commands == [
        ["hdiutil", "detach", str(mount)],
        ["hdiutil", "detach", "-force", str(mount)],
    ]


@pytest.mark.parametrize(
    ("normal_attempts", "retry_delay_seconds", "message"),
    (
        (0, 0.0, "normal_attempts must be positive"),
        (1, -0.1, "retry_delay_seconds must be non-negative"),
    ),
)
def test_read_only_dmg_detach_rejects_invalid_retry_policy(
    normal_attempts: int,
    retry_delay_seconds: float,
    message: str,
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match=message):
        _detach_mounted_dmg(
            tmp_path / "mounted-image",
            normal_attempts=normal_attempts,
            retry_delay_seconds=retry_delay_seconds,
        )


def test_read_only_dmg_cleanup_refuses_to_walk_an_attached_mount(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from cortex.scripts import verify_macos_release as verifier

    mount = tmp_path / "mounted-image"
    mount.mkdir()
    code_resources = mount / "Cortex.app/Contents/_CodeSignature/CodeResources"
    code_resources.parent.mkdir(parents=True)
    code_resources.write_text("signed", encoding="utf-8")
    monkeypatch.setattr(verifier.os.path, "ismount", lambda _path: True)

    with pytest.raises(ReleaseVerificationError, match="still attached"):
        _remove_detached_mountpoint(mount)

    assert code_resources.read_text(encoding="utf-8") == "signed"


def test_release_verifier_does_not_delegate_mount_to_recursive_tempfile_cleanup() -> None:
    source = (_ROOT / "cortex/scripts/verify_macos_release.py").read_text(encoding="utf-8")

    assert 'with tempfile.TemporaryDirectory(prefix="cortex-release-")' not in source
    assert 'tempfile.mkdtemp(prefix="cortex-release-")' in source
    assert "mount.rmdir()" in source


def test_macos_spec_packages_only_sql_migration_resources() -> None:
    spec = (_ROOT / "cortex/scripts/cortex.spec").read_text(encoding="utf-8")
    migration_root = 'CORTEX / "storage" / "migrations"'
    assert f'{migration_root} / "*.sql"' in spec
    assert f'(str({migration_root}), "cortex/storage/migrations")' not in spec


def test_macos_spec_uses_crash_visible_bootstrap_entrypoint() -> None:
    spec = (_ROOT / "cortex/scripts/cortex.spec").read_text(encoding="utf-8")

    assert '"desktop_shell" / "bootstrap.py"' in spec
    assert '"desktop_shell" / "main.py"' not in spec


def test_macos_spec_declares_continuity_camera_device_type() -> None:
    spec = (_ROOT / "cortex/scripts/cortex.spec").read_text(encoding="utf-8")

    assert '"NSCameraUseContinuityCameraDeviceType": True' in spec


def test_macos_spec_packages_bundled_display_fonts() -> None:
    spec = (_ROOT / "cortex/scripts/cortex.spec").read_text(encoding="utf-8")

    assert 'CORTEX / "assets" / "fonts"' in spec
    assert '"cortex/assets/fonts"' in spec


def test_macos_spec_builds_console_native_host_as_a_nested_executable() -> None:
    spec = (_ROOT / "cortex/scripts/cortex.spec").read_text(encoding="utf-8")

    assert '[str(CORTEX / "scripts" / "native_host.py")]' in spec
    assert 'name="CortexNativeHost"' in spec
    native_exe = spec[spec.index("native_host_exe = EXE(") :]
    assert "console=True" in native_exe
    collect = spec[spec.index("coll = COLLECT(") :]
    assert "native_host_exe" in collect
    assert "native_host_a.binaries" in collect
    assert "native_host_a.datas" in collect


def _foreground_plist(**overrides: object) -> dict[str, object]:
    plist: dict[str, object] = {
        "CFBundleIdentifier": "com.cortex.daemon",
        "CFBundleExecutable": "Cortex",
        "CFBundleShortVersionString": __version__,
        "CFBundleVersion": __version__,
        "LSMinimumSystemVersion": "14.0",
        "NSCameraUseContinuityCameraDeviceType": True,
    }
    plist.update(overrides)
    return plist


def test_release_verifier_accepts_foreground_gui_plist_with_or_without_flags() -> None:
    expected = {
        "CFBundleIdentifier": "com.cortex.daemon",
        "CFBundleExecutable": "Cortex",
        "CFBundleShortVersionString": __version__,
        "CFBundleVersion": __version__,
        "LSMinimumSystemVersion": "14.0",
        "NSCameraUseContinuityCameraDeviceType": True,
        "LSBackgroundOnly": False,
        "LSUIElement": False,
    }

    assert _verify_gui_info_plist(_foreground_plist()) == expected
    assert (
        _verify_gui_info_plist(_foreground_plist(LSBackgroundOnly=False, LSUIElement=False))
        == expected
    )


@pytest.mark.parametrize(
    "flags",
    (
        {"LSBackgroundOnly": True},
        {"LSUIElement": True},
        {"LSBackgroundOnly": 1},
    ),
)
def test_release_verifier_rejects_background_only_gui_bundle(flags: dict[str, object]) -> None:
    """PyInstaller inherits ``console`` from the last collected executable.

    The console-capable native host therefore produced ``LSBackgroundOnly``
    bundles whose windows could never become key. That must fail the release
    verifier before any DMG is staged.
    """

    with pytest.raises(ReleaseVerificationError, match="background-only"):
        _verify_gui_info_plist(_foreground_plist(**flags))


def test_release_verifier_rejects_wrong_gui_executable() -> None:
    with pytest.raises(ReleaseVerificationError, match="Info.plist mismatch"):
        _verify_gui_info_plist(_foreground_plist(CFBundleExecutable="CortexNativeHost"))


def test_macos_spec_pins_foreground_application_despite_console_helper() -> None:
    spec = (_ROOT / "cortex/scripts/cortex.spec").read_text(encoding="utf-8")
    bundle = spec[spec.index("app = BUNDLE("):]

    assert '"LSBackgroundOnly": False' in bundle
    assert '"LSUIElement": False' in bundle


@pytest.mark.parametrize(
    ("answers", "refused"),
    [
        ("{'command': 'get_key', 'status': 'ok', 'key': key}", ""),
        ("{'command': 'get_key', 'status': 'ok', 'key': 'cd' * 32}", "another key"),
        ("{'command': 'error', 'status': 'error', 'error': 'invalid_message'}", "no key"),
        ("[key]", "no key"),
    ],
)
def test_the_host_in_a_release_hands_over_the_key_of_its_home(
    tmp_path: Path, answers: str, refused: str
) -> None:
    """One that starts and answers something else is of no use to a browser. What it says is not
    written down anywhere: some day it is a real key."""

    host = tmp_path / "CortexNativeHost"
    host.write_text(
        f"""#!{sys.executable}
import json, pathlib, struct, sys
[size] = struct.unpack('<I', sys.stdin.buffer.read(4))
assert json.loads(sys.stdin.buffer.read(size)) == {{'command': 'get_key'}}
folder, key = pathlib.Path.home() / 'Library/Application Support/Cortex', 'ab' * 32
folder.mkdir(parents=True)
(folder / 'key').write_text(key + '\\n')
response = json.dumps({answers}).encode()
sys.stdout.buffer.write(struct.pack('<I', len(response)) + response)
""",
        encoding="utf-8",
    )
    host.chmod(0o755)
    env = {"PATH": "/usr/bin:/bin", "TMPDIR": str(tmp_path)}
    if refused:
        with pytest.raises(ReleaseVerificationError, match=refused) as why:
            _probe_native_host_executable(host, base_env=env)
        assert "abab" not in str(why.value) and "cdcd" not in str(why.value)
        return
    evidence = _probe_native_host_executable(host, base_env=env)
    assert evidence["response"] == {"command": "get_key", "status": "ok"}
    assert evidence["returncode"] == 0


def _write_approved_release_record(
    root: Path,
    *,
    architecture: str,
    commit: str,
    builder_id: str = "builder-one",
    reviewer_id: str = "reviewer-one",
    tier: str = "independently-reviewed",
    not_run: tuple[str, ...] = (),
) -> Path:
    artifact_name = f"Cortex-{__version__}-macos-{architecture}.dmg"
    artifact = root / artifact_name
    artifact.write_bytes(f"artifact-{architecture}".encode())
    artifact_sha256 = sha256_file(artifact)
    (root / f"Cortex-{__version__}-macos-{architecture}-evidence.zip").write_bytes(
        b"automated evidence"
    )
    (root / f"SHA256SUMS-{architecture}").write_text(
        f"{artifact_sha256}  {artifact_name}\n",
        encoding="utf-8",
    )
    evidence_name = f"manual-evidence-{architecture}.zip"
    (root / evidence_name).write_bytes(b"evidence")
    record = {
        "schema_version": "1.1",
        "assurance_tier": tier,
        "artifact": {
            "version": __version__,
            "filename": artifact_name,
            "sha256": artifact_sha256,
            "git_commit": commit,
            "notarized": True,
        },
        "host": {
            "architecture": architecture,
            "macos_version": "15.0",
            "device_class": "clean test fixture",
            "clean_profile": True,
        },
        "cases": [
            (
                {
                    "id": case_id,
                    "result": "not_run",
                    "observed": f"{case_id} was not exercised on this candidate.",
                    "reason": "Deferred to the next candidate; no hardware for this case.",
                    "evidence_files": [],
                }
                if case_id in not_run
                else {
                    "id": case_id,
                    "result": "passed",
                    "observed": f"Executed {case_id} against the exact candidate artifact.",
                    "evidence_files": [evidence_name],
                }
            )
            for case_id in sorted(REQUIRED_CASE_IDS)
        ],
        "reviewers": (
            [
                {
                    "role": "maintainer",
                    "reviewer_id": builder_id,
                    "signed_at_utc": "2026-08-25T12:00:00Z",
                    "attestation": "I built and exercised this candidate myself.",
                }
            ]
            if tier == "self-attested"
            else [
                {
                    "role": "builder",
                    "reviewer_id": builder_id,
                    "signed_at_utc": "2026-08-25T12:00:00Z",
                    "attestation": "I built and executed this candidate record.",
                },
                {
                    "role": "independent_reviewer",
                    "reviewer_id": reviewer_id,
                    "signed_at_utc": "2026-08-25T13:00:00Z",
                    "attestation": "I independently reviewed this candidate evidence.",
                },
            ]
        ),
        "decision": "release",
    }
    path = root / f"manual-release-evidence-{architecture}.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def test_source_release_smoke_covers_critical_resources() -> None:
    report = inspect_release_resources(_ROOT, frozen=False)
    assert report.cortex_version == __version__
    assert report.checks["font_voice"] != ""
    assert report.checks["font_license"] != ""
    assert report.checks["menu_icon"] != report.checks["menu_icon_paused"]
    assert report.checks["migration_0002"] != ""
    assert report.checks["migration_0003"] != ""
    assert report.checks["migration_0004"] != ""
    assert report.checks["migration_0005"] != ""
    assert report.checks["migration_0006"] != ""
    assert report.checks["browser_source"] == "present"
    assert report.checks["daemon"] == "constructed"
    assert report.checks["link"] == "loaded"


IN_THE_APP = (
    "LICENSE", "NOTICE", "NOTICES.txt",
    "cortex/libs/config/defaults.yaml",
    "cortex/storage/migrations/0001_initial.sql",
    "cortex/storage/migrations/0002.sql",
    "cortex/storage/migrations/0003.sql",
    "cortex/storage/migrations/0004.sql",
    "cortex/storage/migrations/0005.sql",
    "cortex/storage/migrations/0006.sql",
    "cortex/assets/fonts/YsabeauOffice[wght].ttf",
    "cortex/assets/fonts/OFL.txt",
    "cortex/assets/icons/menuTemplate.png",
    "cortex/assets/icons/pausedTemplate@2x.png",
    "browser_extension_chrome/manifest.json",
    "browser_extension_edge/manifest.json",
    f"cortex-somatic-{__version__}.vsix",
)  # fmt: skip


def _an_app(folder: Path) -> Path:
    for name in IN_THE_APP:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(b"fixture")
    return folder


@pytest.mark.parametrize("name", IN_THE_APP)
def test_an_app_without_something_that_belongs_to_it_is_refused(tmp_path: Path, name: str) -> None:
    (_an_app(tmp_path) / name).unlink()
    with pytest.raises(RuntimeError, match="missing or empty|directory is empty|exactly one"):
        inspect_release_resources(tmp_path, frozen=True)


@pytest.mark.parametrize("name", [".env", ".env.local"])
def test_an_app_with_settings_of_its_own_is_refused(tmp_path: Path, name: str) -> None:
    (_an_app(tmp_path) / name).write_text("CORTEX_API__PORT=1111\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="settings of its own"):
        inspect_release_resources(tmp_path, frozen=True)


def test_release_evidence_hashes_every_input(tmp_path: Path) -> None:
    artifact = tmp_path / f"Cortex-{__version__}-macos-arm64.dmg"
    sbom = tmp_path / "cortex-app.spdx.json"
    verification = tmp_path / "release-verification.json"
    artifact.write_bytes(b"immutable artifact")
    sbom.write_text('{"spdxVersion":"SPDX-2.3"}\n', encoding="utf-8")
    verification.write_text('{"status":"passed"}\n', encoding="utf-8")
    output = tmp_path / "evidence"

    metadata_path, sums_path = generate(
        artifact,
        sboms=(sbom,),
        verification=verification,
        output_dir=output,
        expected_tag=None,
        require_clean=False,
        checksum_name="SHA256SUMS-arm64",
    )

    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    records = {item["path"]: item for item in metadata["inputs"]}
    assert records[artifact.name]["sha256"] == sha256_file(artifact)
    sums = sums_path.read_text(encoding="utf-8")
    assert artifact.name in sums
    assert sbom.name in sums
    assert verification.name in sums
    assert metadata_path.name in sums
    assert sums_path.name == "SHA256SUMS-arm64"


def test_release_evidence_records_missing_optional_builder_tool() -> None:
    assert _command(["cortex-builder-tool-that-does-not-exist", "--version"]) == (
        "unavailable (not found)"
    )


@pytest.mark.parametrize("corepack_available", [True, False])
def test_release_evidence_uses_the_same_package_manager_context_as_the_build(
    monkeypatch: pytest.MonkeyPatch, corepack_available: bool,
) -> None:
    from cortex.scripts import generate_release_evidence as evidence

    monkeypatch.setattr(evidence.shutil, "which", lambda _: "/fixture/corepack" if corepack_available else None)
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        # A machine-wide pnpm must never be mistaken for the project pin.
        version = "9.15.9" if kwargs["cwd"] == _ROOT / "cortex/apps/browser_extension" else "12.4.1"
        return subprocess.CompletedProcess(command, 0, stdout=version, stderr="")

    monkeypatch.setattr(evidence.subprocess, "run", run)
    assert evidence._browser_package_manager_version() == "9.15.9"
    expected = ["corepack", "pnpm", "--version"] if corepack_available else ["pnpm", "--version"]
    assert calls[0][0] == expected
    assert calls[0][1]["timeout"] == 30


def test_release_evidence_tool_probe_cannot_hang(monkeypatch: pytest.MonkeyPatch) -> None:
    def timeout(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", timeout)
    assert _command(["fixture-tool", "--version"]) == "unavailable (timeout)"


def test_release_evidence_rejects_checksum_paths(tmp_path: Path) -> None:
    artifact = tmp_path / f"Cortex-{__version__}-macos-arm64.dmg"
    artifact.write_bytes(b"artifact")

    with pytest.raises(ReleaseEvidenceError, match="checksum_name"):
        generate(
            artifact,
            sboms=(),
            verification=None,
            output_dir=tmp_path / "evidence",
            expected_tag=None,
            require_clean=False,
            checksum_name="../SHA256SUMS",
        )


def test_release_evidence_rejects_ambiguous_checksum_basenames(
    tmp_path: Path,
) -> None:
    artifact = tmp_path / f"Cortex-{__version__}-macos-arm64.dmg"
    artifact.write_bytes(b"artifact")
    first = tmp_path / "one" / "sbom.json"
    second = tmp_path / "two" / "sbom.json"
    first.parent.mkdir()
    second.parent.mkdir()
    first.write_text("{}", encoding="utf-8")
    second.write_text("{}", encoding="utf-8")

    with pytest.raises(ReleaseEvidenceError, match="unique basenames"):
        generate(
            artifact,
            sboms=(first, second),
            verification=None,
            output_dir=tmp_path / "evidence",
            expected_tag=None,
            require_clean=False,
        )


def test_release_bundle_scan_finds_embedded_credentials(tmp_path: Path) -> None:
    (tmp_path / "safe.txt").write_text("nothing sensitive", encoding="utf-8")
    credential = b"".join((b"sk-", b"ant-", b"abcdefghijklmnop123456"))
    (tmp_path / "unsafe.bin").write_bytes(b"prefix " + credential + b" suffix")
    findings = _scan_forbidden(tmp_path, personal_roots=())
    assert findings == ["unsafe.bin matches credential rule anthropic-api-key"]


@pytest.mark.parametrize(
    ("payload", "expected_rule"),
    [
        (
            b"AWS_SECRET_ACCESS_KEY=" + b"abcdefghijklmnopqrstuvwxyz1234567890ABCD",
            "credential-assignment",
        ),
        (
            b"-----BEGIN PRIVATE KEY-----\n"
            + b"A" * 64
            + b"\n"
            + b"B" * 64
            + b"\n-----END PRIVATE KEY-----",
            "private-key",
        ),
        (b"AKIA" + b"ABCDEFGHIJKLMNOP", "aws-access-key-id"),
        (b"ASIA" + b"ABCDEFGHIJKLMNOP", "aws-access-key-id"),
        (b"sk-" + b"proj-" + b"abcdefghijklmnopqrstuvwxyz123456", "openai-api-key"),
        (b"ghp_" + b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJ", "github-token"),
        (b"github_" + b"pat_" + b"abcdefghijklmnopqrstuv", "github-token"),
        (b"ghs_123456_" + b"header.payload.signature-material", "github-token"),
        (b"xoxb-" + b"1234567890-abcdefghijkl", "slack-token"),
        (b"xapp-" + b"1234567890-abcdefghijkl", "slack-token"),
        (b"xwfp-" + b"1234567890-abcdefghijkl", "slack-token"),
    ],
    ids=(
        "aws-secret-assignment",
        "private-key",
        "aws-long-term-access-id",
        "aws-temporary-access-id",
        "openai-project-key",
        "github-classic-pat",
        "github-fine-grained-pat",
        "github-stateless-installation-token",
        "slack-bot-token",
        "slack-app-token",
        "slack-workflow-token",
    ),
)
def test_release_bundle_scan_rejects_high_confidence_secret_forms(
    tmp_path: Path,
    payload: bytes,
    expected_rule: str,
) -> None:
    (tmp_path / "unsafe.bin").write_bytes(payload)

    assert _scan_forbidden(tmp_path, personal_roots=()) == [
        f"unsafe.bin matches credential rule {expected_rule}"
    ]


def test_release_bundle_scan_detects_pattern_across_read_boundary(tmp_path: Path) -> None:
    prefix = b"x" * (1024 * 1024 - 3)
    credential = b"".join((b"sk-", b"ant-", b"abcdefghijklmnop123456"))
    (tmp_path / "boundary.bin").write_bytes(prefix + b" " + credential)

    assert _scan_forbidden(tmp_path, personal_roots=()) == [
        "boundary.bin matches credential rule anthropic-api-key"
    ]


def test_release_bundle_scan_detects_long_token_across_read_boundary(tmp_path: Path) -> None:
    prefix = b"x" * (1024 * 1024 - 1001) + b" "
    credential = b"".join((b"ghs_123456_", b"a" * 1500))
    (tmp_path / "boundary.bin").write_bytes(prefix + credential + b" ")

    assert _scan_forbidden(tmp_path, personal_roots=()) == [
        "boundary.bin matches credential rule github-token"
    ]


def test_release_bundle_scan_ignores_detector_literals_and_generic_runner_paths(
    tmp_path: Path,
) -> None:
    (tmp_path / "detector.js").write_bytes(rb"/\bsk-ant-[A-Za-z0-9_-]{16,}\b/gu")
    (tmp_path / "dependency.bin").write_bytes(
        b"debug metadata /Users/runner/work/dependency/source.c"
    )

    assert _scan_forbidden(tmp_path, personal_roots=()) == []


@pytest.mark.parametrize(
    "placeholder",
    (
        b"AKIAIOSFODNN7EXAMPLE",
        b"AKIAI44QH8DHBEXAMPLE",
        b"AKIA111111111EXAMPLE",
        b"AKIA222222222EXAMPLE",
    ),
)
def test_release_bundle_scan_ignores_official_aws_example_ids(
    tmp_path: Path,
    placeholder: bytes,
) -> None:
    (tmp_path / "examples.json").write_bytes(b'{"AccessKeyId":"' + placeholder + b'"}')

    assert _scan_forbidden(tmp_path, personal_roots=(), sensitive_values=()) == []


def test_release_bundle_scan_ignores_parser_markers_and_token_shapes_in_opaque_binaries(
    tmp_path: Path,
) -> None:
    payload = b"".join(
        (
            b"\xcf\xfa\xed\xfe\x00\x00\x00\x00",
            b"-----BEGIN PRIVATE KEY-----",
            b"sk-",
            b"abcdefghijklmnopqrstuvwxyz1234567890",
            b"ghp_",
            b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJ",
        )
    )
    (tmp_path / "libcrypto-fixture.dylib").write_bytes(payload)

    assert _scan_forbidden(tmp_path, personal_roots=(), sensitive_values=()) == []


def test_release_bundle_scan_finds_exact_sensitive_value_in_opaque_binary(
    tmp_path: Path,
) -> None:
    secret = b"release-secret-value-1234567890"
    (tmp_path / "compiled.bin").write_bytes(b"\x00\xffprefix" + secret + b"suffix")

    assert _scan_forbidden(
        tmp_path,
        personal_roots=(),
        sensitive_values=(("TEST_RELEASE_SECRET", secret),),
    ) == ["compiled.bin contains exact sensitive value TEST_RELEASE_SECRET"]


def test_release_bundle_scan_finds_exact_sensitive_value_across_read_boundary(
    tmp_path: Path,
) -> None:
    secret = b"exact-release-secret-crossing-the-stream-boundary"
    prefix = b"\x00" + b"x" * (1024 * 1024 - 12)
    (tmp_path / "compiled.bin").write_bytes(prefix + secret + b"suffix")

    assert _scan_forbidden(
        tmp_path,
        personal_roots=(),
        sensitive_values=(("TEST_RELEASE_SECRET", secret),),
    ) == ["compiled.bin contains exact sensitive value TEST_RELEASE_SECRET"]


def test_release_bundle_scan_requires_complete_private_key_not_parser_header(
    tmp_path: Path,
) -> None:
    (tmp_path / "pem-parser.txt").write_bytes(
        b"accepted marker: -----BEGIN PRIVATE KEY-----"
    )

    assert _scan_forbidden(tmp_path, personal_roots=(), sensitive_values=()) == []


@pytest.mark.parametrize(
    "kind,preamble",
    (
        (b"PRIVATE KEY", b""),
        (b"ENCRYPTED PRIVATE KEY", b""),
        (
            b"RSA PRIVATE KEY",
            b"Proc-Type: 4,ENCRYPTED\nDEK-Info: AES-256-CBC,0123456789ABCDEF\n\n",
        ),
    ),
)
def test_release_bundle_scan_finds_compact_and_encrypted_private_keys(
    tmp_path: Path,
    kind: bytes,
    preamble: bytes,
) -> None:
    (tmp_path / "private-key.pem").write_bytes(
        b"-----BEGIN "
        + kind
        + b"-----\n"
        + preamble
        + b"A" * 64
        + b"\n-----END "
        + kind
        + b"-----"
    )

    assert _scan_forbidden(
        tmp_path,
        personal_roots=(),
        sensitive_values=(),
    ) == ["private-key.pem matches credential rule private-key"]


@pytest.mark.parametrize(
    "declaration",
    (
        b'AWS_SECRET_ACCESS_KEY = "AWS_SECRET_ACCESS_KEY"',
        b"aws_secret_access_key=aws_secret_access_key",
        b"ANTHROPIC_API_KEY = ANTHROPIC_API_KEY",
    ),
)
def test_release_bundle_scan_ignores_same_named_sdk_constants_and_parameters(
    tmp_path: Path,
    declaration: bytes,
) -> None:
    (tmp_path / "sdk.py").write_bytes(declaration)

    assert _scan_forbidden(tmp_path, personal_roots=(), sensitive_values=()) == []


def test_release_bundle_scan_still_checks_personal_roots_in_opaque_binaries(
    tmp_path: Path,
) -> None:
    (tmp_path / "compiled.bin").write_bytes(
        b"\x00\xff debug metadata /Users/alice/private-project/source.c"
    )

    assert _scan_forbidden(
        tmp_path,
        personal_roots=("/Users/alice",),
        sensitive_values=(),
    ) == ["compiled.bin contains a non-generic local home path"]


def test_release_bundle_scan_rejects_explicit_personal_build_root(tmp_path: Path) -> None:
    (tmp_path / "compiled.bin").write_bytes(b"debug metadata /Users/alice/private-project/source.c")

    assert _scan_forbidden(tmp_path, personal_roots=("/Users/alice",)) == [
        "compiled.bin contains a non-generic local home path"
    ]


def test_release_bundle_scan_does_not_confuse_home_prefixes(tmp_path: Path) -> None:
    (tmp_path / "compiled.bin").write_bytes(b"debug metadata /Users/alice2/project/source.c")

    assert _scan_forbidden(tmp_path, personal_roots=("/Users/alice",)) == []


def test_default_personal_roots_captures_local_home(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HOME", "/Users/alice")
    monkeypatch.delenv("USERPROFILE", raising=False)

    assert _default_personal_roots() == ("/Users/alice",)


def test_default_personal_roots_excludes_generic_build_accounts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HOME", "/Users/runner")
    monkeypatch.setenv("USERPROFILE", "C:\\Users\\runneradmin")

    assert _default_personal_roots() == ()


def test_release_bundle_scan_fails_closed_on_unreadable_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unreadable = tmp_path / "unreadable.bin"
    unreadable.write_bytes(b"content")
    original_open = Path.open

    def deny_unreadable_open(path: Path, *args: Any, **kwargs: Any) -> Any:
        if path == unreadable:
            raise PermissionError("simulated unreadable bundle member")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny_unreadable_open)

    assert _scan_forbidden(tmp_path, personal_roots=()) == [
        "unreadable.bin could not be scanned (PermissionError)"
    ]


def test_manual_release_template_is_valid_and_cannot_be_released() -> None:
    schema = json.loads(
        (_ROOT / "docs/release/manual-release-evidence.schema.json").read_text(encoding="utf-8")
    )
    template = json.loads(
        (_ROOT / "docs/release/manual-release-evidence.template.json").read_text(encoding="utf-8")
    )
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    assert list(validator.iter_errors(template)) == []
    assert template["decision"] == "block"
    assert template["schema_version"] == "1.1"
    assert template["assurance_tier"] == "self-attested"
    assert {item["role"] for item in template["reviewers"]} == {"maintainer"}

    false_release = deepcopy(template)
    false_release["decision"] = "release"
    assert list(validator.iter_errors(false_release)) != []


def test_release_record_validator_requires_complete_two_architecture_evidence(
    tmp_path: Path,
) -> None:
    commit = "a" * 40
    _write_approved_release_record(tmp_path, architecture="arm64", commit=commit)
    _write_approved_release_record(tmp_path, architecture="x86_64", commit=commit)

    report = validate_release_records(
        tmp_path,
        asset_dir=tmp_path,
        expected_version=__version__,
        expected_commit=commit,
    )

    assert report["status"] == "passed"
    assert report["architectures"] == ["arm64", "x86_64"]


def test_release_record_validator_rejects_reviewer_role_overlap(
    tmp_path: Path,
) -> None:
    commit = "b" * 40
    _write_approved_release_record(
        tmp_path,
        architecture="arm64",
        commit=commit,
        builder_id="same-person",
        reviewer_id="same-person",
    )
    _write_approved_release_record(tmp_path, architecture="x86_64", commit=commit)

    with pytest.raises(ReleaseRecordError, match="identities overlap"):
        validate_release_records(
            tmp_path,
            asset_dir=tmp_path,
            expected_version=__version__,
            expected_commit=commit,
        )


def test_release_record_validator_rejects_incomplete_case_catalog(
    tmp_path: Path,
) -> None:
    commit = "c" * 40
    arm_record = _write_approved_release_record(tmp_path, architecture="arm64", commit=commit)
    _write_approved_release_record(tmp_path, architecture="x86_64", commit=commit)
    payload = json.loads(arm_record.read_text(encoding="utf-8"))
    payload["cases"].pop()
    arm_record.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ReleaseRecordError, match="violates schema"):
        validate_release_records(
            tmp_path,
            asset_dir=tmp_path,
            expected_version=__version__,
            expected_commit=commit,
        )


def test_release_record_validator_rejects_artifact_hash_mismatch(
    tmp_path: Path,
) -> None:
    commit = "d" * 40
    _write_approved_release_record(tmp_path, architecture="arm64", commit=commit)
    _write_approved_release_record(tmp_path, architecture="x86_64", commit=commit)
    (tmp_path / f"Cortex-{__version__}-macos-arm64.dmg").write_bytes(b"tampered")

    with pytest.raises(ReleaseRecordError, match="hash mismatch"):
        validate_release_records(
            tmp_path,
            asset_dir=tmp_path,
            expected_version=__version__,
            expected_commit=commit,
        )


def test_release_record_validator_rejects_automated_asset_as_manual_evidence(
    tmp_path: Path,
) -> None:
    commit = "e" * 40
    arm_record = _write_approved_release_record(tmp_path, architecture="arm64", commit=commit)
    _write_approved_release_record(tmp_path, architecture="x86_64", commit=commit)
    payload = json.loads(arm_record.read_text(encoding="utf-8"))
    payload["cases"][0]["evidence_files"] = [f"Cortex-{__version__}-macos-arm64.dmg"]
    arm_record.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ReleaseRecordError, match="non-manual"):
        validate_release_records(
            tmp_path,
            asset_dir=tmp_path,
            expected_version=__version__,
            expected_commit=commit,
        )


def test_release_record_validator_accepts_self_attested_single_architecture(
    tmp_path: Path,
) -> None:
    commit = "f" * 40
    _write_approved_release_record(
        tmp_path,
        architecture="arm64",
        commit=commit,
        tier="self-attested",
        not_run=("onboarding.keyboard_voiceover", "update.migration"),
    )

    report = validate_release_records(
        tmp_path,
        asset_dir=tmp_path,
        expected_version=__version__,
        expected_commit=commit,
        tier="self-attested",
    )

    assert report["assurance_tier"] == "self-attested"
    assert report["hardware_verified_architectures"] == ["arm64"]
    assert report["ci_only_architectures"] == ["x86_64"]
    assert report["cases_not_run"] == {
        "arm64": ["onboarding.keyboard_voiceover", "update.migration"]
    }
    assert report["independent_reviewer_ids"] == []
    notes = render_assurance_notes(report, workflow_run_url="https://example.invalid/run/1")
    assert "Tier: self-attested" in notes
    assert "`x86_64`: **CI-verified only**" in notes
    assert "not run: onboarding.keyboard_voiceover, update.migration" in notes


def test_release_record_validator_requires_core_cases_even_when_self_attested(
    tmp_path: Path,
) -> None:
    commit = "1" * 40
    _write_approved_release_record(
        tmp_path,
        architecture="arm64",
        commit=commit,
        tier="self-attested",
        not_run=("browser.chrome_native",),
    )

    with pytest.raises(ReleaseRecordError, match="core case browser.chrome_native"):
        validate_release_records(
            tmp_path,
            asset_dir=tmp_path,
            expected_version=__version__,
            expected_commit=commit,
        )
    assert CORE_CASE_IDS <= REQUIRED_CASE_IDS


def test_release_record_validator_rejects_not_run_in_independently_reviewed_tier(
    tmp_path: Path,
) -> None:
    commit = "2" * 40
    _write_approved_release_record(
        tmp_path,
        architecture="arm64",
        commit=commit,
        not_run=("export.delete",),
    )
    _write_approved_release_record(tmp_path, architecture="x86_64", commit=commit)

    with pytest.raises(ReleaseRecordError, match="requires every case to pass"):
        validate_release_records(
            tmp_path,
            asset_dir=tmp_path,
            expected_version=__version__,
            expected_commit=commit,
        )


def test_release_record_validator_rejects_operator_tier_mismatch(tmp_path: Path) -> None:
    commit = "3" * 40
    _write_approved_release_record(tmp_path, architecture="arm64", commit=commit, tier="self-attested")

    with pytest.raises(ReleaseRecordError, match="operator requested"):
        validate_release_records(
            tmp_path,
            asset_dir=tmp_path,
            expected_version=__version__,
            expected_commit=commit,
            tier="independently-reviewed",
        )


def test_release_record_validator_independent_tier_still_needs_both_architectures(
    tmp_path: Path,
) -> None:
    commit = "4" * 40
    _write_approved_release_record(tmp_path, architecture="arm64", commit=commit)

    with pytest.raises(ReleaseRecordError, match="must cover"):
        validate_release_records(
            tmp_path,
            asset_dir=tmp_path,
            expected_version=__version__,
            expected_commit=commit,
        )


def test_release_record_schema_requires_reason_for_not_run_cases(tmp_path: Path) -> None:
    commit = "5" * 40
    record = _write_approved_release_record(
        tmp_path,
        architecture="arm64",
        commit=commit,
        tier="self-attested",
        not_run=("export.delete",),
    )
    payload = json.loads(record.read_text(encoding="utf-8"))
    for case in payload["cases"]:
        if case["result"] == "not_run":
            case.pop("reason")
    record.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ReleaseRecordError, match="violates schema"):
        validate_release_records(
            tmp_path,
            asset_dir=tmp_path,
            expected_version=__version__,
            expected_commit=commit,
        )


def test_independently_reviewed_notes_state_both_architectures(tmp_path: Path) -> None:
    commit = "6" * 40
    _write_approved_release_record(tmp_path, architecture="arm64", commit=commit)
    _write_approved_release_record(tmp_path, architecture="x86_64", commit=commit)

    report = validate_release_records(
        tmp_path,
        asset_dir=tmp_path,
        expected_version=__version__,
        expected_commit=commit,
    )
    notes = render_assurance_notes(report)

    assert report["ci_only_architectures"] == []
    assert "Tier: independently reviewed" in notes
    assert "CI-verified only" not in notes
