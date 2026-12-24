"""A Cortex as it was up to 0.6, as far as anybody can tell who finds it on this Mac: a process of its
own with the name of the app, which has both ports.

    <a folder>/Cortex.app/Contents/MacOS/Cortex -I -S earlier.py <http> <socket> <the file of its day>

It tells everybody how it is, refuses whatever else it is asked without its key, and knows nothing of
proofs. If it gets a signal it lets its ports go, writes its day down, and is gone a moment later. That
took up to twenty seconds, for it showed how the session had been.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TAKES = 1.0
"""Seconds from the signal to its end."""


class Earlier:
    """One that runs. ``refuses`` is what it says to a question that it does not know: 0.4 did not find
    that, and 0.5 and 0.6 wanted their key first."""

    def __init__(self, folder: Path, ports: tuple[int, int], *, refuses: int = 401) -> None:
        # It is run by this Python and by no package of it, so it needs nothing of the tests.
        from cortex.tests.support.held import held_by

        self.day = folder / "day.txt"
        program = folder / "Cortex.app" / "Contents" / "MacOS" / "Cortex"
        program.parent.mkdir(parents=True)
        program.symlink_to(os.path.realpath(sys.executable))
        line = (str(program), "-I", "-S", __file__, *map(str, ports), str(self.day), str(refuses))
        self.process = subprocess.Popen(
            [*held_by(os.getpid()), *line], stdout=subprocess.PIPE, text=True, start_new_session=True,
        )  # fmt: skip
        assert self.process.stdout is not None
        self.number = int(self.process.stdout.readline())

    @property
    def runs(self) -> bool:
        return self.process.poll() is None

    def kill(self) -> None:
        if self.runs:
            os.killpg(self.process.pid, signal.SIGKILL)
        self.process.communicate()


def main(http: int, other: int, day: Path, refuses: int) -> None:
    over = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            known = self.path == "/health"
            self._say(200 if known else refuses, {"version": "0.6.0"} if known else {"detail": "no"})

        def do_POST(self) -> None:
            self._say(401, {"detail": "Missing or invalid capability token"})

        def _say(self, code: int, what: object) -> None:
            said = json.dumps(what).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(said)))
            self.end_headers()
            self.wfile.write(said)

        def log_message(self, *_: object) -> None: ...

    signal.signal(signal.SIGTERM, lambda *_: over.set())
    servers = [ThreadingHTTPServer(("127.0.0.1", port), Handler) for port in (http, other)]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    print(os.getpid(), flush=True)
    over.wait()
    for server in servers:
        server.shutdown()
        server.server_close()
    time.sleep(TAKES)
    day.write_text("written down")


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4]))


__all__ = ["Earlier"]
