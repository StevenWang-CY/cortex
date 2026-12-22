#!/usr/bin/env bash
# Canonical Python gate used by both pull-request and release workflows.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${ROOT_DIR}"

UV_RUN=(uv run --project cortex --locked --extra dev --extra codegen)

"${UV_RUN[@]}" ruff check cortex/ packages/countermand/
"${UV_RUN[@]}" mypy --config-file cortex/pyproject.toml cortex/ --strict
"${UV_RUN[@]}" mypy --config-file packages/countermand/pyproject.toml packages/countermand/src
"${UV_RUN[@]}" pytest --rootdir packages/countermand -c packages/countermand/pyproject.toml \
    packages/countermand/tests

WHEEL_DIR="$(mktemp -d "${TMPDIR:-/tmp}/cortex-wheel.XXXXXX")"
cleanup() {
    rm -rf "${WHEEL_DIR}"
}
trap cleanup EXIT
"${UV_RUN[@]}" python -m pip wheel --no-deps ./cortex --wheel-dir "${WHEEL_DIR}"
"${UV_RUN[@]}" python cortex/scripts/verify_python_artifact.py "${WHEEL_DIR}"/cortex-*.whl

export QT_QPA_PLATFORM=offscreen
# The parent suite includes test_desktop_shell_isolation.py, which executes all
# 64 process-global Qt-stub tests in a dedicated child interpreter. Do not run
# test_desktop_shell.py again here: without that wrapper's isolation flag it can
# bind real PySide6/AppKit under the offscreen platform and crash in native
# window decoration code.
#
# ``--cov-config`` is explicit on purpose. Coverage looks for its config in
# the working directory, which here is the repository root; the settings live
# in ``cortex/pyproject.toml``, so without this the whole ``[tool.coverage]``
# block — ``fail_under`` included — is silently ignored. That is how a
# declared 85 % floor sat in the repository for releases without ever being
# enforced, and without ``omit`` ever excluding the test modules from the
# denominator.
"${UV_RUN[@]}" pytest cortex/tests/ \
    --ignore=cortex/tests/unit/test_desktop_shell.py \
    --cov --cov-config=cortex/pyproject.toml --cov-report=term:skip-covered
