"""The network between one Mac and the relay, as bad as a test wants it to be."""

from __future__ import annotations

import asyncio
import contextlib

_A_PIECE = 16 * 1024


class Way:
    """A Mac dials ``port`` and comes out at the relay. What goes through is counted, and kept as it was
    for whoever looks for something in it that nobody should be able to read there.

    ``late`` are the seconds that every piece takes in each direction. ``breaks_after`` ends each
    connection after so many bytes, wherever in a letter that is. While it ``is_cut`` nobody comes
    through.
    """

    def __init__(self, to: int) -> None:
        self.port, self._to = 0, to
        self.late, self.breaks_after = 0.0, 0
        self.is_cut = False
        self.visits = 0
        self.heard = bytearray()
        self._open: set[asyncio.StreamWriter] = set()
        self._door: asyncio.Server | None = None

    async def opens(self) -> Way:
        self._door = await asyncio.start_server(self._comes, "127.0.0.1", 0)
        self.port = int(self._door.sockets[0].getsockname()[1])
        return self

    async def closes(self) -> None:
        self.cut()
        if self._door is not None:
            self._door.close()

    # -- what happens to it --------------------------------------------------------

    def cut(self) -> None:
        """Every connection ends at once, and there is no new one before it :meth:`heals`."""

        self.is_cut = True
        self.breaks()

    def breaks(self) -> None:
        """Every connection ends at once, and the next one gets through."""

        for end in self._open:
            end.transport.abort()

    def heals(self) -> None:
        self.is_cut, self.late, self.breaks_after = False, 0.0, 0

    # -- inside --------------------------------------------------------------------

    async def _comes(self, hears: asyncio.StreamReader, says: asyncio.StreamWriter) -> None:
        self.visits += 1
        self._open.add(says)
        beyond: asyncio.StreamWriter | None = None
        try:
            if self.is_cut:
                return
            hears_beyond, beyond = await asyncio.open_connection("127.0.0.1", self._to)
            self._open.add(beyond)
            through = [0]
            going = [
                asyncio.create_task(self._carries(hears, beyond, through)),
                asyncio.create_task(self._carries(hears_beyond, says, through)),
            ]
            await asyncio.wait(going, return_when=asyncio.FIRST_COMPLETED)
            for one in going:
                one.cancel()
            await asyncio.gather(*going, return_exceptions=True)
        except OSError:
            pass
        finally:
            for end in filter(None, (says, beyond)):
                self._open.discard(end)
                end.transport.abort()

    async def _carries(
        self, hears: asyncio.StreamReader, says: asyncio.StreamWriter, through: list[int]
    ) -> None:
        """One direction. A piece that is late holds up nothing that comes after it any longer."""

        clock = asyncio.get_running_loop().time
        waiting: asyncio.Queue[tuple[float, bytes]] = asyncio.Queue()

        async def reads() -> None:
            while piece := await hears.read(_A_PIECE):
                waiting.put_nowait((clock() + self.late, piece))
            waiting.put_nowait((clock() + self.late, b""))

        reading = asyncio.create_task(reads())
        try:
            with contextlib.suppress(ConnectionError):
                while True:
                    due, piece = await waiting.get()
                    await asyncio.sleep(max(0.0, due - clock()))
                    if not piece:
                        return
                    if self.breaks_after:
                        piece = piece[: max(0, self.breaks_after - through[0])]
                    self.heard += piece
                    says.write(piece)
                    await says.drain()
                    through[0] += len(piece)
                    if self.breaks_after and through[0] >= self.breaks_after:
                        return
        finally:
            reading.cancel()
            await asyncio.gather(reading, return_exceptions=True)


__all__ = ["Way"]
