"""What a line in the log says, and how to have more of them."""

from __future__ import annotations

import io
import json
import logging
import re
from collections.abc import Iterator
from typing import Any

import pytest

from cortex.libs.logging import configure_logging, correlation_scope, write_more

MODULE = "cortex.services.somewhere"


Written = pytest.CaptureFixture[str]


@pytest.fixture
def written(capsys: Written) -> Iterator[Written]:
    """What this process writes."""

    root = logging.getLogger()
    level = root.level
    yield capsys
    root.setLevel(level)
    write_more(False)
    # Ours writes to what pytest closes now. The next test would hear of that.
    for ours in [one for one in root.handlers if type(one).__module__.startswith("cortex.")]:
        root.removeHandler(ours)


def begin(**how: Any) -> None:
    """Set it up in a process in which nobody has done so yet. pytest listens too, and puts
    its own listeners back after each test."""

    logging.getLogger().handlers.clear()
    configure_logging(**how)


def test_a_line_says_when_how_serious_from_where_and_what(written: Written) -> None:
    begin(json_format=False)
    logging.getLogger(MODULE).warning("The day %s", "begins")
    assert re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z WARNING cortex\.services\.somewhere:"
        r" The day begins\n",
        written.readouterr().out,
    )


def test_a_program_can_read_it_too(written: Written) -> None:
    begin(json_format=True)
    logging.getLogger(MODULE).info("“Quiet”\nuntil nine")
    (line,) = written.readouterr().out.splitlines()
    said = json.loads(line)
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT[\d:.]+Z", said.pop("time"))
    assert said == {"level": "INFO", "logger": MODULE, "message": "“Quiet”\nuntil nine"}


@pytest.mark.parametrize("as_json", [True, False])
def test_every_line_says_which_request_it_belongs_to(
    written: Written, as_json: bool
) -> None:
    begin(json_format=as_json)
    with correlation_scope("cid_of_this_one"):
        logging.getLogger(MODULE).info("inside")
    logging.getLogger(MODULE).info("outside")
    inside, outside = written.readouterr().out.splitlines()
    assert "cid_of_this_one" in inside and "cid_of_this_one" not in outside


@pytest.mark.parametrize("as_json", [True, False])
def test_a_mistake_says_where_it_was_made(written: Written, as_json: bool) -> None:
    begin(json_format=as_json)
    try:
        raise LookupError("nobody there")
    except LookupError:
        logging.getLogger(MODULE).exception("That failed")
    said = written.readouterr().out
    assert "That failed" in said and "LookupError: nobody there" in said and "Traceback" in said


def test_the_last_call_counts(written: Written) -> None:
    begin(level="INFO", json_format=True)
    configure_logging(level="warning", json_format=False)
    logging.getLogger(MODULE).info("not this")
    logging.getLogger(MODULE).warning("but this")
    (line,) = written.readouterr().out.splitlines()
    assert line.endswith(f"WARNING {MODULE}: but this")


def test_an_app_that_writes_to_a_file_of_its_own_goes_on_with_it(
    written: Written,
) -> None:
    logging.getLogger().handlers.clear()
    file = io.StringIO()
    theirs = logging.StreamHandler(file)
    theirs.setFormatter(logging.Formatter("in the file: %(message)s"))
    logging.getLogger().addHandler(theirs)
    configure_logging()
    logging.getLogger(MODULE).info("hello")
    assert (file.getvalue(), written.readouterr().out) == ("in the file: hello\n", "")


def test_more_is_written_as_long_as_somebody_wants_that(written: Written) -> None:
    begin(level="INFO", json_format=True)
    ours, theirs = logging.getLogger(MODULE), logging.getLogger("websockets.server")
    write_more(True)
    ours.debug("one")
    theirs.debug("nobody asked for that")
    write_more(False)
    ours.debug("two")
    ours.info("three")
    assert re.findall(r'"message": "(.*?)"', written.readouterr().out) == ["one", "three"]


def test_switched_off_again_it_goes_by_what_holds_for_all(written: Written) -> None:
    begin(level="DEBUG")
    write_more(True)
    write_more(False)
    logging.getLogger(MODULE).debug("still here")
    assert "still here" in written.readouterr().out
