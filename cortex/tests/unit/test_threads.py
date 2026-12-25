"""What is done in other threads, and that nobody has to wait for them at the end."""

from __future__ import annotations

import asyncio
import subprocess
import sys
import threading
import time

import pytest

from cortex.application.threads import OneThread, OwnThreads


async def test_whoever_asks_gets_the_answer_or_the_error() -> None:
    asyncio.get_running_loop().set_default_executor(OwnThreads())
    assert await asyncio.to_thread(sorted, [2, 1]) == [1, 2]
    with pytest.raises(ZeroDivisionError):
        await asyncio.to_thread(lambda: 1 // 0)
    here = threading.get_ident()
    assert here not in await asyncio.gather(*(asyncio.to_thread(threading.get_ident) for _ in range(20)))


async def test_nobody_stands_behind_one_that_hangs() -> None:
    asyncio.get_running_loop().set_default_executor(OwnThreads())
    release = threading.Event()
    hanging = [asyncio.ensure_future(asyncio.to_thread(release.wait, 30)) for _ in range(40)]
    async with asyncio.timeout(5):
        assert await asyncio.to_thread(lambda: "done") == "done"
    release.set()
    await asyncio.gather(*hanging)


async def test_one_thread_does_one_thing_after_the_other() -> None:
    loop, one, done = asyncio.get_running_loop(), OneThread("one"), []

    def work(number: int) -> int:
        time.sleep(0.002 * (5 - number))
        done.append(number)
        return threading.get_ident()

    doing = [loop.run_in_executor(one, work, number) for number in range(5)]
    one.shutdown()
    assert len({*await asyncio.gather(*doing)}) == 1
    assert done == [0, 1, 2, 3, 4], "also what was given to it before it was told to end"


HANGS = """
import asyncio, sys, time
from cortex.application.threads import OneThread, OwnThreads

async def main():
    loop = asyncio.get_running_loop()
    loop.set_default_executor(OwnThreads())
    hanging = [loop.run_in_executor(OneThread("one"), time.sleep, 60), loop.run_in_executor(None, time.sleep, 60)]
    await asyncio.sleep(0.1)
    for one in hanging:
        one.cancel()
    print("over", flush=True)

asyncio.run(main())
"""


def test_the_process_does_not_wait_for_what_hangs() -> None:
    began = time.monotonic()
    done = subprocess.run([sys.executable, "-c", HANGS], capture_output=True, text=True, timeout=30)
    assert (done.returncode, done.stdout, done.stderr) == (0, "over\n", "")
    assert time.monotonic() - began < 15
