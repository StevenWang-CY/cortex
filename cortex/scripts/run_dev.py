"""The daemon by itself, from a checkout, in the terminal in which it was started::

    python -m cortex.scripts.run_dev             # until Ctrl+C, or until somebody quits it
    python -m cortex.scripts.run_dev --instead   # end the one that runs already, first
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence

from cortex.application.urgency import unhurried
from cortex.libs.auth.local_token import load_token_or_none
from cortex.libs.config.settings import get_config
from cortex.libs.logging import configure_logging
from cortex.libs.utils.daemon_process import DaemonProcess
from cortex.services.runtime_daemon import CortexDaemon

logger = logging.getLogger(__name__)


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cortex-dev", description="The daemon by itself.")
    parser.add_argument("--instead", action="store_true", help="end the one that runs already")
    instead = parser.parse_args(arguments).instead

    config = get_config()
    configure_logging(config.logging.level, config.logging.format == "json")
    process = DaemonProcess()
    if there := process.find():
        if not instead:
            numbers = ", ".join(map(str, sorted(there)))
            logger.error("Cortex runs already (%s). End it, or use --instead", numbers)
            return 1
        came_of_it = process.stop(load_token_or_none() or "", logger.info)
        if came_of_it.outcome == "failed":
            logger.error("%s", came_of_it.why)
            return 1
    unhurried()
    try:
        asyncio.run(CortexDaemon(config).run())
    except KeyboardInterrupt:
        pass
    except Exception as error:
        logger.error("Cortex has not begun: %s", error, exc_info=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
