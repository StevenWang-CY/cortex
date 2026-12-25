"""The daemon by itself, from a checkout, in the terminal in which it was started::

    python -m cortex.scripts.run_dev             # until Ctrl+C, or until somebody quits it
    python -m cortex.scripts.run_dev --instead   # end the one that runs already, first
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from collections.abc import Sequence
from typing import NoReturn

from cortex.application.urgency import unhurried
from cortex.libs.auth.local_token import load_token_or_none
from cortex.libs.config.settings import get_config
from cortex.libs.logging import configure_logging
from cortex.libs.utils.daemon_process import DaemonProcess
from cortex.services.runtime_daemon import CortexDaemon

logger = logging.getLogger(__name__)


def main() -> NoReturn:
    """The whole program. It is over as soon as the daemon is.

    A thread may still wait for a disk or for the Keychain then. Python would wait for that thread
    before it ends, and nobody could say for how long.
    """

    code = run(sys.argv[1:])
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


def run(arguments: Sequence[str]) -> int:
    """From its beginning to its end. Returns the exit code."""

    parser = argparse.ArgumentParser(prog="cortex-dev", description="The daemon by itself.")
    parser.add_argument("--instead", action="store_true", help="end the one that runs already")
    instead = parser.parse_args(arguments).instead

    config = get_config()
    configure_logging(config.logging.level, config.logging.format == "json")
    process = DaemonProcess()
    if there := process.find():
        if not instead:
            numbers = ", ".join(map(str, sorted(there)))
            logger.error("Cortex is already running (%s). End it, or use --instead", numbers)
            return 1
        came_of_it = process.stop(load_token_or_none() or "", logger.info)
        if came_of_it.outcome == "failed":
            logger.error("%s", came_of_it.why)
            return 1
    unhurried()
    runner = asyncio.Runner()
    try:
        runner.run(CortexDaemon(config).run())
    except KeyboardInterrupt:
        pass
    except Exception as error:
        logger.error("Cortex has not begun: %s", error, exc_info=True)
        return 1
    finally:
        # Not the runner: that would wait for whatever hangs.
        runner.get_loop().close()
    return 0


if __name__ == "__main__":
    main()
