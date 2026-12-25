"""Work that takes a while is never done where a window waits, and its answer comes home."""

from __future__ import annotations

import threading
import time

import pytest
import shiboken6
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QWidget

from cortex.apps.desktop_shell.views import errands as module
from cortex.apps.desktop_shell.views.errands import Errands
from cortex.tests.support.desktop import pump, until


def unwanted(answer: object) -> None:
    pytest.fail(f"nobody asked for {answer!r}")


def test_the_work_is_done_elsewhere_and_the_answer_comes_here() -> None:
    here = threading.get_ident()
    answers: list[tuple[int, int]] = []
    errands = Errands()
    errands.run(
        errands, threading.get_ident, lambda there: answers.append((there, threading.get_ident())),
        unwanted,
    )
    assert answers == [], "nobody has waited for it"
    until(lambda: bool(answers))
    [(there, heard)] = answers
    assert there != here and heard == here


def test_what_goes_wrong_is_an_answer_too_and_the_only_one() -> None:
    failed: list[tuple[Exception, int]] = []

    def work() -> None:
        raise OSError("the disk is full")

    errands = Errands()
    errands.run(errands, work, unwanted, lambda error: failed.append((error, threading.get_ident())))
    until(lambda: bool(failed))
    [(error, heard)] = failed
    assert str(error) == "the disk is full" and heard == threading.get_ident()


def test_several_at_a_time_do_not_wait_for_one_another() -> None:
    gate = threading.Event()
    heard: list[str] = []
    errands = Errands()
    errands.run(errands, lambda: gate.wait(5), lambda _: heard.append("slow"), unwanted)
    errands.run(errands, lambda: None, lambda _: heard.append("quick"), unwanted)
    until(lambda: bool(heard))
    assert heard == ["quick"]
    gate.set()
    until(lambda: len(heard) == 2)


def test_what_was_pressed_right_before_the_end_is_still_done(monkeypatch: pytest.MonkeyPatch) -> None:
    """And nobody waits for long, whatever it is that hangs."""

    monkeypatch.setattr(module, "_A_MOMENT", 0.5)
    done: list[str] = []
    gate = threading.Event()
    errands = Errands()
    errands.run(errands, lambda: gate.wait(20), lambda _: None, lambda _: None)
    time.sleep(0.3)
    errands.run(errands, lambda: (time.sleep(0.1), done.append("a name")), lambda _: None, unwanted)
    before = time.monotonic()
    errands.finish()
    assert done == ["a name"] and time.monotonic() - before < 5
    before = time.monotonic()
    time.sleep(0.5)
    errands.finish()
    assert time.monotonic() - before < 5, "one that was begun long ago is not waited for"
    gate.set()


@pytest.mark.parametrize("goes", [True, False])
def test_an_answer_for_somebody_who_is_gone_is_dropped(goes: bool) -> None:
    """The errands live as long as the app does, and a window does not."""

    gate = threading.Event()
    heard: list[str] = []
    errands, window = Errands(), QWidget()

    def work() -> str:
        gate.wait(5)
        if not goes:
            raise OSError("and nobody wants to know")
        return "nobody wants to know"

    errands.run(window, work, unwanted, unwanted)
    errands.run(errands, lambda: gate.wait(5), lambda _: heard.append("this one is still here"), unwanted)
    shiboken6.delete(window)
    gate.set()
    until(lambda: bool(heard) and not errands._asked)
    assert heard == ["this one is still here"]


def test_whoever_asks_is_let_go_of_in_their_own_thread() -> None:
    """Qt's things must not come to their end in another one."""

    ended: list[int] = []
    errands, asker = Errands(), QObject()
    asker.destroyed.connect(lambda: ended.append(threading.get_ident()))
    errands.run(asker, lambda: None, lambda _: None, unwanted)
    del asker
    until(lambda: bool(ended))
    assert ended == [threading.get_ident()]


def test_errands_that_are_gone_themselves_say_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    wrong: list[threading.ExceptHookArgs] = []
    monkeypatch.setattr(threading, "excepthook", wrong.append)
    gate, began = threading.Event(), threading.Event()
    window = QWidget()

    def work() -> str:
        began.set()
        gate.wait(5)
        return "too late"

    Errands(window).run(window, work, unwanted, unwanted)
    assert began.wait(5)
    [errand] = [one for one in threading.enumerate() if one.name == "cortex-errand"]
    shiboken6.delete(window)
    gate.set()
    errand.join(5)
    assert not errand.is_alive()
    pump()
    assert wrong == []


def test_nobody_waits_for_them_when_the_app_quits() -> None:
    gate, began = threading.Event(), threading.Event()

    def work() -> None:
        began.set()
        gate.wait(5)

    errands = Errands()
    errands.run(errands, work, lambda _: None, unwanted)
    assert began.wait(5)
    assert all(one.daemon for one in threading.enumerate() if one.name == "cortex-errand")
    gate.set()
