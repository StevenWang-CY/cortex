"""The daemon by itself, in a terminal."""

from __future__ import annotations

import pytest

from cortex.libs.utils.daemon_process import DaemonProcess, Stopped
from cortex.scripts import run_dev


class Started:
    """What became of the daemon that was started, without one."""

    def __init__(self, patch: pytest.MonkeyPatch) -> None:
        self.times = 0
        self.fails: BaseException | None = None
        started = self

        class Daemon:
            def __init__(self, config: object) -> None:
                pass

            async def run(self) -> None:
                started.times += 1
                if started.fails is not None:
                    raise started.fails

        patch.setattr(run_dev, "CortexDaemon", Daemon)
        patch.setattr(run_dev, "configure_logging", lambda *_: None)
        patch.setattr(run_dev, "unhurried", lambda: None)


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> Started:
    monkeypatch.setattr(DaemonProcess, "find", lambda self: set())
    return Started(monkeypatch)


def test_it_runs_until_somebody_ends_it(started: Started) -> None:
    assert run_dev.main([]) == 0
    started.fails = KeyboardInterrupt()
    assert run_dev.main([]) == 0
    assert started.times == 2


def test_whoever_starts_it_learns_that_it_has_not_begun(
    started: Started, caplog: pytest.LogCaptureFixture
) -> None:
    started.fails = RuntimeError("Port 9472 cannot be had")
    assert run_dev.main([]) == 1
    assert "Port 9472 cannot be had" in caplog.text


def test_one_that_runs_already_is_left_alone_unless_somebody_says_otherwise(
    started: Started, monkeypatch: pytest.MonkeyPatch
) -> None:
    stops: list[str] = []

    def stop(self: DaemonProcess, key: str, note: object) -> Stopped:
        stops.append(key)
        return Stopped("stopped", "asked")

    monkeypatch.setattr(DaemonProcess, "find", lambda self: {4711})
    monkeypatch.setattr(DaemonProcess, "stop", stop)
    assert run_dev.main([]) == 1
    assert (stops, started.times) == ([], 0)
    assert run_dev.main(["--instead"]) == 0
    assert (len(stops), started.times) == (1, 1)


def test_nothing_begins_beside_one_that_does_not_end(
    started: Started, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(DaemonProcess, "find", lambda self: {4711})
    monkeypatch.setattr(DaemonProcess, "stop", lambda *_: Stopped("failed", why="It is still there."))
    assert run_dev.main(["--instead"]) == 1
    assert started.times == 0
