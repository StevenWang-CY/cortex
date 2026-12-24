#!/usr/bin/env bash
# =============================================================================
# Cortex macOS Build Pipeline
#
# Produces dist/Cortex-<version>-macos-<arch>.dmg from the project source.
# Steps: extensions → PyInstaller → sign app → DMG → sign → notarize → verify
# =============================================================================
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
CORTEX_DIR="${ROOT_DIR}/cortex"
DIST_DIR="${ROOT_DIR}/dist"
SPEC_FILE="${CORTEX_DIR}/scripts/cortex.spec"
ENTITLEMENTS="${CORTEX_DIR}/scripts/cortex_entitlements.plist"

echo "=== Cortex macOS Build ==="
echo "Root: ${ROOT_DIR}"

cd "${ROOT_DIR}"

# A release build must use the environment created from cortex/uv.lock. Do not
# fall back to a shell/system interpreter whose dependency graph is unknown.
PYTHON_BIN="${CORTEX_DIR}/.venv/bin/python"
if [ ! -x "${PYTHON_BIN}" ]; then
    echo "[FATAL] Locked project interpreter is missing at ${PYTHON_BIN}. Run uv sync --project cortex --locked --all-extras." >&2
    exit 1
fi

check_node_version() {
    if ! command -v node &>/dev/null; then
        echo "[FATAL] Node is required to build bundled integrations" >&2
        return 1
    fi
    local expected actual
    expected=$(<"${ROOT_DIR}/.node-version")
    actual=$(node -p 'process.versions.node')
    if [ "${actual}" != "${expected}" ]; then
        echo "[FATAL] Node ${actual} does not match repository pin ${expected}" >&2
        return 1
    fi
}

# pyproject.toml is the sole version source. Refuse to package stale generated
# Python/extension surfaces before spending minutes on native builds.
"${PYTHON_BIN}" -m cortex.scripts.sync_versions --check
CORTEX_VERSION=$("${PYTHON_BIN}" -m cortex.scripts.sync_versions --print)
ARTIFACT_ARCH="${CORTEX_ARTIFACT_ARCH:-$(uname -m)}"
REQUIRE_NOTARIZATION="${CORTEX_REQUIRE_NOTARIZATION:-0}"
SKIP_APP_PROBES="${CORTEX_SKIP_APP_PROBES:-0}"
SIGN_IDENTITY="${CORTEX_SIGN_IDENTITY:--}"
EVIDENCE_DIR="${CORTEX_RELEASE_EVIDENCE_DIR:-${DIST_DIR}/evidence-${ARTIFACT_ARCH}}"

case "${ARTIFACT_ARCH}" in
    arm64|x86_64) ;;
    *)
        echo "[FATAL] Unsupported CORTEX_ARTIFACT_ARCH=${ARTIFACT_ARCH}; expected arm64 or x86_64" >&2
        exit 1
        ;;
esac
if [ "${REQUIRE_NOTARIZATION}" = "1" ]; then
    if [ "${SIGN_IDENTITY}" = "-" ] || [ -z "${CORTEX_NOTARIZE_PROFILE:-}" ]; then
        echo "[FATAL] Production release requires CORTEX_SIGN_IDENTITY and CORTEX_NOTARIZE_PROFILE" >&2
        exit 1
    fi
    if [ "${SKIP_APP_PROBES}" = "1" ]; then
        echo "[FATAL] Production notarized builds cannot skip app executable probes" >&2
        exit 1
    fi
fi
# generate_release_evidence hashes every file it finds in the evidence
# directory, so members left by a previous local build would be bound into
# this build's SHA256SUMS. Only a directory under dist/ is cleared
# automatically; any other non-empty target must be emptied by the caller.
if [ -d "${EVIDENCE_DIR}" ] && [ -n "$(ls -A "${EVIDENCE_DIR}" 2>/dev/null)" ]; then
    case "$(cd "${EVIDENCE_DIR}" && pwd)" in
        "${DIST_DIR}"/*)
            echo "→ Clearing previous evidence in ${EVIDENCE_DIR}"
            rm -rf "${EVIDENCE_DIR}"
            ;;
        *)
            echo "[FATAL] Evidence directory ${EVIDENCE_DIR} is not empty and is outside ${DIST_DIR}; refusing to mix builds" >&2
            exit 1
            ;;
    esac
fi
mkdir -p "${EVIDENCE_DIR}"
export CORTEX_ARTIFACT_ARCH="${ARTIFACT_ARCH}"

# Non-interactive bash launched from GUI tools often lacks Homebrew/NVM paths.
# Keep a toolchain already selected by the caller (for example setup-node in
# release CI) authoritative, then append common macOS fallback locations.
# Prepending these directories can silently replace the pinned Node binary with
# an unrelated Homebrew version installed on the runner.
export PATH="${PATH}:/opt/homebrew/bin:/usr/local/bin"
if ! command -v npm &>/dev/null && [ -s "${HOME}/.nvm/nvm.sh" ]; then
    # shellcheck disable=SC1090,SC1091
    source "${HOME}/.nvm/nvm.sh"
    nvm use --silent default >/dev/null 2>&1 || true
fi

DMG_STAGE_DIR=""

cleanup() {
    # Clean up temporary DMG staging directory.
    if [ -n "${DMG_STAGE_DIR}" ] && [ -d "${DMG_STAGE_DIR}" ]; then
        rm -rf "${DMG_STAGE_DIR}"
    fi
}

trap cleanup EXIT

# ── Step 1: Build Chrome extension ──────────────────────────────────────────
EXT_DIR="${CORTEX_DIR}/apps/browser_extension"
if [ "${CORTEX_SKIP_EXT_BUILD:-0}" = "1" ]; then
    echo "→ Skipping browser extension build (CORTEX_SKIP_EXT_BUILD=1)"
else
    echo "→ Building Chrome and Edge extensions..."
    (
        cd "${EXT_DIR}"
        check_node_version
        EXPECTED_PNPM=$(node -p 'require("./package.json").packageManager.replace(/^pnpm@/, "")')
        if command -v corepack &>/dev/null; then
            PNPM_CMD=(corepack pnpm)
        elif command -v pnpm &>/dev/null; then
            PNPM_CMD=(pnpm)
        else
            echo "ERROR: pnpm/corepack not installed; cannot consume pnpm-lock.yaml" >&2
            exit 1
        fi
        ACTUAL_PNPM=$("${PNPM_CMD[@]}" --version)
        if [ "${ACTUAL_PNPM}" != "${EXPECTED_PNPM}" ]; then
            echo "[FATAL] pnpm ${ACTUAL_PNPM} does not match packageManager pin ${EXPECTED_PNPM}" >&2
            exit 1
        fi
        "${PNPM_CMD[@]}" install --frozen-lockfile
        "${PNPM_CMD[@]}" build
    )
fi

# ── Step 2: Build VS Code extension ────────────────────────────────────────
# The version-consistency gate above proves the VS Code manifest agrees with
# the canonical project version, so both the expected VSIX and bundled spec
# resolve the same immutable artifact name.
VSIX="${CORTEX_DIR}/apps/vscode_extension/cortex-somatic-${CORTEX_VERSION}.vsix"
VSCODE_EXT_DIR="${CORTEX_DIR}/apps/vscode_extension"
if [ "${CORTEX_SKIP_VSCODE_EXT_BUILD:-0}" = "1" ]; then
    echo "→ Skipping VS Code extension build (CORTEX_SKIP_VSCODE_EXT_BUILD=1)"
else
    echo "→ Building VS Code extension..."
    (
        cd "${VSCODE_EXT_DIR}"
        check_node_version
        if command -v npm &>/dev/null; then
            npm ci
            npm run compile
            npm exec -- vsce package --out "${VSIX}"
        else
            echo "ERROR: npm not installed; cannot build VS Code extension" >&2
            exit 1
        fi
    )
fi

# ── Step 3: Verify VSIX ────────────────────────────────────────────────────
if [ ! -f "${VSIX}" ]; then
    echo "ERROR: VSIX not found at ${VSIX}" >&2
    echo "Build it with: cd cortex/apps/vscode_extension && npm ci && npm exec -- vsce package --out cortex-somatic-${CORTEX_VERSION}.vsix" >&2
    exit 1
fi
echo "→ VSIX found"

# ── Step 4: The icon ──────────────────────────────────────────────────────
# Drawn by cortex/scripts/draw_icons.py and kept in the repository. PyInstaller
# goes on without one, and the app then has the grey sheet of a nameless program.
ICON_ICNS="${CORTEX_DIR}/assets/cortex.icns"
# cortex:icon-guard:begin
if [ ! -s "${ICON_ICNS}" ]; then
    echo "[FATAL] There is no icon at ${ICON_ICNS}: python -m cortex.scripts.draw_icons" >&2
    exit 1
fi
# cortex:icon-guard:end

# ── Step 5: Run PyInstaller ────────────────────────────────────────────────
echo "→ Running PyInstaller..."
export CORTEX_ROOT="${ROOT_DIR}"
"${PYTHON_BIN}" -m PyInstaller "${SPEC_FILE}" --noconfirm --clean --distpath "${DIST_DIR}" --workpath "${ROOT_DIR}/build/pyinstaller"

APP_PATH="${DIST_DIR}/Cortex.app"
if [ ! -d "${APP_PATH}" ]; then
    echo "ERROR: App bundle not found at ${APP_PATH}" >&2
    exit 1
fi
NATIVE_HOST_PATH="${APP_PATH}/Contents/MacOS/CortexNativeHost"
if [ ! -x "${NATIVE_HOST_PATH}" ]; then
    echo "ERROR: Self-contained native messaging host not found at ${NATIVE_HOST_PATH}" >&2
    exit 1
fi

# ── Step 6: Code sign ──────────────────────────────────────────────────────
echo "→ Code signing with: ${SIGN_IDENTITY}"

# For ad-hoc signing, we must NOT use --options runtime (hardened runtime).
# Hardened runtime enforces library validation which rejects ad-hoc-signed
# libraries with different (or no) Team IDs — breaking Python.framework loading.
# For Developer ID signing, hardened runtime is required for notarization.
if [ "${SIGN_IDENTITY}" = "-" ]; then
    # Ad-hoc: sign all nested binaries first (same identity), no hardened runtime
    echo "  (ad-hoc mode: signing nested binaries individually)"
    find "${APP_PATH}" -type f \( -name "*.dylib" -o -name "*.so" \) -exec \
        codesign --force --sign - {} \; 2>/dev/null
    # Sign Python framework explicitly
    PYTHON_FW=$(find "${APP_PATH}" -name "Python" -path "*/Python.framework/*" -type f 2>/dev/null | head -1)
    if [ -n "${PYTHON_FW}" ]; then
        codesign --force --sign - "${PYTHON_FW}"
    fi
    # Sign both executable entry points and then the bundle. The native host is
    # invoked directly by Chrome/Edge, so it needs a valid nested signature of
    # its own even though it shares the app's Frameworks directory.
    codesign --force --sign - "${NATIVE_HOST_PATH}"
    codesign --force --sign - --entitlements "${ENTITLEMENTS}" "${APP_PATH}/Contents/MacOS/Cortex"
    codesign --force --sign - --entitlements "${ENTITLEMENTS}" "${APP_PATH}"
else
    # Developer ID: recursively establish valid nested signatures first,
    # WITHOUT the GUI entitlements — Python.framework, Qt frameworks, and every
    # extension module only need the hardened runtime. Then replace the native
    # host's signature explicitly (Chrome and Edge execute it directly) and
    # reseal the outer app without --deep but with the camera entitlement that
    # only the GUI executable needs. This ordering keeps the browser helper least-privileged and stops stamping
    # hardware entitlements onto thousands of nested libraries.
    codesign --force --options runtime --timestamp --deep \
        --sign "${SIGN_IDENTITY}" \
        "${APP_PATH}"
    codesign --force --options runtime --timestamp \
        --sign "${SIGN_IDENTITY}" \
        "${NATIVE_HOST_PATH}"
    codesign --force --options runtime --timestamp \
        --sign "${SIGN_IDENTITY}" \
        --entitlements "${ENTITLEMENTS}" \
        "${APP_PATH}"
fi

# Post-sign verification — catches signing regressions before the user
# sees a Gatekeeper bounce. ``codesign --verify`` is authoritative for
# both ad-hoc and Developer ID bundles; ``spctl`` is warn-only for
# ad-hoc because Gatekeeper rejects unsigned binaries by design.
if ! codesign --verify --deep --strict --verbose=2 "${APP_PATH}" \
    2>&1 | tee "${EVIDENCE_DIR}/codesign-verify-app.txt"; then
    echo "[FATAL] codesign --verify failed for ${APP_PATH}" >&2
    exit 1
fi
if ! codesign --verify --strict --verbose=2 "${NATIVE_HOST_PATH}"; then
    echo "[FATAL] codesign --verify failed for ${NATIVE_HOST_PATH}" >&2
    exit 1
fi
if [ "${SIGN_IDENTITY}" = "-" ]; then
    # Ad-hoc builds are rejected by Gatekeeper by design; record the assessment
    # as warn-only evidence. Production builds assess after stapling instead.
    spctl -a -vv --type execute "${APP_PATH}" \
        > "${EVIDENCE_DIR}/spctl-app.txt" 2>&1 || true
fi

BUILT_ARCHS=$(lipo -archs "${APP_PATH}/Contents/MacOS/Cortex")
if [ "${BUILT_ARCHS}" != "${ARTIFACT_ARCH}" ]; then
    echo "[FATAL] Built architecture ${BUILT_ARCHS} does not equal ${ARTIFACT_ARCH}" >&2
    exit 1
fi
NATIVE_HOST_ARCHS=$(lipo -archs "${NATIVE_HOST_PATH}")
if [ "${NATIVE_HOST_ARCHS}" != "${ARTIFACT_ARCH}" ]; then
    echo "[FATAL] Native host architecture ${NATIVE_HOST_ARCHS} does not equal ${ARTIFACT_ARCH}" >&2
    exit 1
fi
echo "${BUILT_ARCHS}" > "${EVIDENCE_DIR}/architectures.txt"

# ── Step 7: Notarize and staple the application bundle ───────────────────
# Apple's ticket lookup needs a network connection on first launch; stapling
# the bundle itself (not only the disk image) keeps the dragged-out copy valid
# offline. The DMG receives its own signature, ticket, and staple below.
notarize_and_staple() {
    local submission="$1"
    local stapled_target="$2"
    local label="$3"
    local args=(
        submit "${submission}"
        --keychain-profile "${CORTEX_NOTARIZE_PROFILE}"
        --wait
        --timeout "${CORTEX_NOTARIZE_TIMEOUT:-30m}"
        --output-format json
    )
    if [ -n "${CORTEX_NOTARIZE_KEYCHAIN:-}" ]; then
        args+=(--keychain "${CORTEX_NOTARIZE_KEYCHAIN}")
    fi
    xcrun notarytool "${args[@]}" \
        | tee "${EVIDENCE_DIR}/notarytool-submit-${label}.json"
    "${PYTHON_BIN}" - "${EVIDENCE_DIR}/notarytool-submit-${label}.json" "${EVIDENCE_DIR}/notary-request-id-${label}.txt" <<'PY'
import json
import sys
from pathlib import Path

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
request_id = str(payload.get("id") or "").strip()
if not request_id:
    raise SystemExit(f"Apple gave the request no number: {payload!r}")
Path(sys.argv[2]).write_text(request_id + "\n", encoding="utf-8")
PY
    local request_id
    IFS= read -r request_id < "${EVIDENCE_DIR}/notary-request-id-${label}.txt"
    local log_args=(
        log "${request_id}"
        --keychain-profile "${CORTEX_NOTARIZE_PROFILE}"
    )
    if [ -n "${CORTEX_NOTARIZE_KEYCHAIN:-}" ]; then
        log_args+=(--keychain "${CORTEX_NOTARIZE_KEYCHAIN}")
    fi
    xcrun notarytool "${log_args[@]}" \
        > "${EVIDENCE_DIR}/notarytool-log-${label}.json"
    # The verdict comes last: if Apple refuses, its log says why.
    "${PYTHON_BIN}" - "${EVIDENCE_DIR}/notarytool-submit-${label}.json" "${EVIDENCE_DIR}/notarytool-log-${label}.json" <<'PY'
import json
import sys
from pathlib import Path

said, log = (json.loads(Path(path).read_text(encoding="utf-8")) for path in sys.argv[1:3])
if said.get("status") != "Accepted":
    why = "\n".join(f"  {one.get('path')}: {one.get('message')}" for one in log.get("issues") or [])
    raise SystemExit(f"Apple did not notarize it: {said.get('status')!r}\n{why or log}")
PY
    xcrun stapler staple "${stapled_target}"
    xcrun stapler validate "${stapled_target}" \
        2>&1 | tee "${EVIDENCE_DIR}/stapler-validate-${label}.txt"
}

if [ "${SIGN_IDENTITY}" != "-" ] && [ -n "${CORTEX_NOTARIZE_PROFILE:-}" ]; then
    echo "→ Notarizing application bundle..."
    APP_NOTARY_ZIP="$(mktemp "${TMPDIR:-/tmp}/cortex-app-notary.XXXXXX").zip"
    ditto -c -k --keepParent "${APP_PATH}" "${APP_NOTARY_ZIP}"
    notarize_and_staple "${APP_NOTARY_ZIP}" "${APP_PATH}" "app"
    rm -f "${APP_NOTARY_ZIP}"
    # Gatekeeper assessment of the stapled bundle is only meaningful now.
    spctl -a -vv --type execute "${APP_PATH}" \
        > "${EVIDENCE_DIR}/spctl-app.txt" 2>&1 || true
    echo "→ Application bundle notarized and stapled"
fi

# ── Step 8: Create DMG ────────────────────────────────────────────────────
DMG_PATH="${DIST_DIR}/Cortex-${CORTEX_VERSION}-macos-${ARTIFACT_ARCH}.dmg"
DMG_VOLUME_NAME="Cortex ${CORTEX_VERSION}"
echo "→ Creating DMG..."
DMG_STAGE_DIR="$(mktemp -d /tmp/cortex_dmg_stage.XXXXXX)"
cp -R "${APP_PATH}" "${DMG_STAGE_DIR}/Cortex.app"
# The payload layout is owned by Cortex, not by a presentation tool. Keep one
# canonical image builder locally and in CI so tool availability cannot change
# either the volume contents or the code-signature preservation behavior.
ln -s /Applications "${DMG_STAGE_DIR}/Applications"
# How Finder shows it: cortex/scripts/arrange_disk_image.py.
cp "${CORTEX_DIR}/assets/disk-image.DS_Store" "${DMG_STAGE_DIR}/.DS_Store"

# A versioned volume label prevents a prior quarantined Finder exercise from
# reserving the next release's exact /Volumes/<label>/Cortex.app identity under
# macOS App Management/System Policy. A changed candidate must use a changed
# version, so the release build never reuses the failed candidate's mount path.
if ! "${PYTHON_BIN}" -m cortex.scripts.create_macos_dmg \
    --volume-name "${DMG_VOLUME_NAME}" \
    --source-dir "${DMG_STAGE_DIR}" \
    --output "${DMG_PATH}" \
    --evidence-dir "${EVIDENCE_DIR}"; then
    echo "[FATAL] DMG creation failed via canonical hdiutil builder" >&2
    exit 1
fi

if [ ! -f "${DMG_PATH}" ]; then
    echo "ERROR: DMG was not generated at ${DMG_PATH}" >&2
    exit 1
fi

# Verify DMG integrity — corrupt UDZO archives bounce silently at
# install time, so block the build now if hdiutil disagrees.
if ! hdiutil verify "${DMG_PATH}"; then
    echo "[FATAL] hdiutil verify failed for ${DMG_PATH}" >&2
    exit 1
fi

# The DMG is the outermost distributable container. Apple requires each
# signable nested container to be signed from the inside out, so a Developer
# ID release must sign the finished disk image before submitting that exact
# byte sequence for notarization. A notarization ticket alone is not a DMG
# signature: Gatekeeper otherwise reports ``source=no usable signature``.
if [ "${SIGN_IDENTITY}" != "-" ]; then
    echo "→ Code signing DMG..."
    codesign --sign "${SIGN_IDENTITY}" \
        --timestamp \
        --identifier "com.cortex.daemon.dmg" \
        "${DMG_PATH}"
    if ! codesign --verify --strict --verbose=2 "${DMG_PATH}" \
        2>&1 | tee "${EVIDENCE_DIR}/codesign-verify-dmg.txt"; then
        echo "[FATAL] codesign --verify failed for ${DMG_PATH}" >&2
        exit 1
    fi
    codesign -dv --verbose=4 "${DMG_PATH}" \
        2>&1 | tee "${EVIDENCE_DIR}/codesign-display-dmg.txt"
else
    echo "→ Skipping DMG signing (ad-hoc development build)"
fi

# ── Step 9: Notarize and staple the disk image ────────────────────────────
if [ "${SIGN_IDENTITY}" != "-" ] && [ -n "${CORTEX_NOTARIZE_PROFILE:-}" ]; then
    echo "→ Notarizing DMG..."
    notarize_and_staple "${DMG_PATH}" "${DMG_PATH}" "dmg"
    # Compatibility names consumed by the release verifier and evidence docs.
    cp "${EVIDENCE_DIR}/notarytool-submit-dmg.json" "${EVIDENCE_DIR}/notarytool-submit.json"
    cp "${EVIDENCE_DIR}/notarytool-log-dmg.json" "${EVIDENCE_DIR}/notarytool-log.json"
    cp "${EVIDENCE_DIR}/notary-request-id-dmg.txt" "${EVIDENCE_DIR}/notary-request-id.txt"
    echo "→ Notarization complete"
else
    echo "→ Skipping notarization (no Developer ID or CORTEX_NOTARIZE_PROFILE not set)"
    echo "  For production: set CORTEX_SIGN_IDENTITY and CORTEX_NOTARIZE_PROFILE"
fi

# ── Step 10: Verify the mounted artifact and emit local provenance ─────────
VERIFY_ARGS=(
    "${DMG_PATH}"
    --expected-arch "${ARTIFACT_ARCH}"
    --output "${EVIDENCE_DIR}/release-verification.json"
)
if [ "${REQUIRE_NOTARIZATION}" = "1" ]; then
    VERIFY_ARGS+=(--require-notarized)
fi
if [ "${SKIP_APP_PROBES}" = "1" ]; then
    VERIFY_ARGS+=(--skip-app-probes)
fi
"${PYTHON_BIN}" -m cortex.scripts.verify_macos_release "${VERIFY_ARGS[@]}"

EVIDENCE_ARGS=(
    --artifact "${DMG_PATH}"
    --verification "${EVIDENCE_DIR}/release-verification.json"
    --output-dir "${EVIDENCE_DIR}"
    --checksum-name "SHA256SUMS-${ARTIFACT_ARCH}"
)
if [ "${REQUIRE_NOTARIZATION}" = "1" ]; then
    EVIDENCE_ARGS+=(--require-clean)
fi
if [ -n "${CORTEX_RELEASE_TAG:-}" ]; then
    EVIDENCE_ARGS+=(--expected-tag "${CORTEX_RELEASE_TAG}")
fi
"${PYTHON_BIN}" -m cortex.scripts.generate_release_evidence "${EVIDENCE_ARGS[@]}"

# ── Step 11: Summary ──────────────────────────────────────────────────────
echo ""
echo "=== Build Complete ==="
echo "  App:  ${APP_PATH}"
echo "  DMG:  ${DMG_PATH}"
echo "  Evidence: ${EVIDENCE_DIR}"
echo ""
echo "To test: open ${DMG_PATH}"
