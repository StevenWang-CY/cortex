"""What is not needed yet is not loaded yet: it costs time, and memory for a whole day."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

LATER = (
    "AVFoundation", "AppKit", "PySide6", "Quartz", "Vision", "anthropic", "boto3", "cryptography",
    "keyring", "matplotlib", "numpy", "objc", "prometheus_client", "truststore",
)  # fmt: skip
"""Of macOS what is asked comes with the first question, and the rest with whoever wants it: what
seals and opens letters with the first other Mac."""


def test_to_build_the_daemon_takes_nothing_large(tmp_path: Path) -> None:
    code = (
        "import sys\n"
        "import cortex.scripts.run_dev\n"
        "from cortex.libs.config.settings import CortexConfig\n"
        "from cortex.services.runtime_daemon import CortexDaemon\n"
        "CortexDaemon(CortexConfig())\n"
        f"print(*sorted(set({LATER!r}) & set(sys.modules)))\n"
    )
    # The way to the packages of the suite: with another HOME, Python would look elsewhere.
    way = os.pathsep.join(entry for entry in sys.path if entry)
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True, timeout=60,
        env={**os.environ, "PYTHONPATH": way},
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    assert done.stdout.split() == []
