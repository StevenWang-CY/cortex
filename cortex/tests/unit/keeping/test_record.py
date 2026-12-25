"""One thing that is written down as a whole."""

from __future__ import annotations

from cortex.services.keeping.record import Record
from cortex.tests.support.shelf import Shelf


async def test_what_could_not_be_written_is_as_soon_as_there_is_room() -> None:
    shelf, says = Shelf(), {"it": "is on"}
    record = Record(shelf, "something", lambda: dict(says))
    assert await record.write() and record.written
    shelf.broken = True
    says["it"] = "is off"
    assert not await record.write() and not record.written
    says["it"] = "is on again"
    for _ in range(3):
        assert not await record.write()
    assert len(shelf.waiting) == 1, "it waits once, however often it fails"
    await shelf.works_again()
    assert record.written and not shelf.waiting
    assert await record.read() == {"it": "is on again"}, "how it is by now"
