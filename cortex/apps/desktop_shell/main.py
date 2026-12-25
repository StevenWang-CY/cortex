"""Starts the desktop app.

``--release-smoke`` looks into what was packed instead, and starts nothing.
"""

from __future__ import annotations

import signal
import sys

from cortex.libs.logging.structured import configure_logging


def main() -> int:
    if "--release-smoke" in sys.argv:
        from cortex.scripts.release_smoke import main as look_into_it

        return look_into_it()
    # Until the app can end in order there is nothing to be put in order, and Control-C ends it there
    # and then. Python's own way is an error wherever the program is just then, and one in the
    # middle of an import may reach nobody.
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    configure_logging(level="INFO", json_format=False)
    from cortex.apps.desktop_shell.app.life import run

    return run()


if __name__ == "__main__":
    from cortex.apps.desktop_shell.bootstrap import run_guarded

    sys.exit(run_guarded(main))
