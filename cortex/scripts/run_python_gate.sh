#!/usr/bin/env bash
# Canonical Python gate used by both pull-request and release workflows.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${ROOT_DIR}"

UV_RUN=(uv run --project cortex --locked --extra dev)

"${UV_RUN[@]}" ruff check cortex/ packages/countermand/ research/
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

# ``--cov-config`` is explicit on purpose. Coverage looks for its settings in the
# working directory, which is the repository root here; they live in
# ``cortex/pyproject.toml``. Without this line ``fail_under`` and ``omit`` are
# silently ignored.
"${UV_RUN[@]}" pytest cortex/tests/ \
    --cov --cov-config=cortex/pyproject.toml --cov-report=term:skip-covered
