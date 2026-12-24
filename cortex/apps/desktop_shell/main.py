"""Starts the desktop app.

``--release-smoke`` looks into what was packed instead, and starts nothing.
"""

from __future__ import annotations

import sys

from cortex.libs.logging.structured import configure_logging


def main() -> int:
    if "--release-smoke" in sys.argv:
        from cortex.scripts.release_smoke import main as look_into_it

        return look_into_it()
    configure_logging(level="INFO", json_format=False)
    from cortex.apps.desktop_shell.app.life import run

    return run()


if __name__ == "__main__":
    from cortex.apps.desktop_shell.bootstrap import run_guarded

    sys.exit(run_guarded(main))
