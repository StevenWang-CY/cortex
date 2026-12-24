"""How much energy the work on the pictures takes, as macOS counts it, and how much this Mac
draws from its battery."""

from __future__ import annotations

import ctypes
import os
import re
import subprocess
import time
from dataclasses import dataclass
from typing import Any


class Meter:
    """The energy of this process, and of the parts of the chip, between two moments.

    macOS counts both by itself and tells them to anybody: for a process with
    ``proc_pid_rusage``, for the chip with the counters called "Energy Model".
    """

    def __init__(self) -> None:
        self._chip = Chip()

    def __enter__(self) -> Meter:
        self._chip.since()
        self._begin, self._used = time.perf_counter(), _usage()
        return self

    def __exit__(self, *_: object) -> None:
        used = _usage()
        self.seconds = time.perf_counter() - self._begin
        spent = {key: used[key] - self._used[key] for key in used}
        self.processor = spent["energy_nj"] * 1e-9
        """Joules, of this process."""
        self.share = (spent["user_time"] + spent["system_time"]) * _tick() / self.seconds
        """Of one core."""
        self.wakes = (spent["pkg_idle_wkups"] + spent["interrupt_wkups"]) / self.seconds
        self.chip = self._chip.since()
        """Joules, of every part of the chip and all programs."""
        self.engine = sum(joules for part, joules in self.chip.items() if part.startswith("ANE"))
        self.load = os.getloadavg()[0]

    @property
    def joules(self) -> float:
        return self.processor + self.engine


_USED = (
    "user_time system_time pkg_idle_wkups interrupt_wkups pageins wired_size resident_size "
    "phys_footprint proc_start_abstime proc_exit_abstime child_user_time child_system_time "
    "child_pkg_idle_wkups child_interrupt_wkups child_pageins child_elapsed_abstime "
    "diskio_bytesread diskio_byteswritten qos_default qos_maintenance qos_background "
    "qos_utility qos_legacy qos_user_initiated qos_user_interactive billed_system_time "
    "serviced_system_time logical_writes lifetime_max_phys_footprint instructions cycles "
    "billed_energy serviced_energy interval_max_phys_footprint runnable_time flags user_ptime "
    "system_ptime pinstructions pcycles energy_nj penergy_nj"
).split()


def _usage() -> dict[str, int]:
    """``rusage_info_v6`` of this process."""

    room = (ctypes.c_uint64 * 80)()
    library = ctypes.CDLL("/usr/lib/libproc.dylib")
    if library.proc_pid_rusage(os.getpid(), 6, ctypes.byref(room)):
        raise SystemExit("macOS does not say how much energy this takes. It needs macOS 13.")
    # The first two numbers are the identifier of the program.
    return dict(zip(_USED, room[2:], strict=False))


def _tick() -> float:
    """Seconds in one unit of processor time."""

    numbers = (ctypes.c_uint32 * 2)()
    ctypes.CDLL(None).mach_timebase_info(ctypes.byref(numbers))
    return float(numbers[0]) / float(numbers[1]) * 1e-9


class Chip:
    """The counters of the chip, through ``libIOReport``."""

    _UNITS = {"mJ": 1e-3, "uJ": 1e-6, "nJ": 1e-9}

    def __init__(self) -> None:
        import Foundation  # noqa: F401 - so that dictionaries of macOS are Python's
        import objc

        def python(at: int) -> Any:
            return objc.objc_object(c_void_p=at)

        self._python = python
        self._address = objc.pyobjc_id
        report = self._report = ctypes.CDLL("/usr/lib/libIOReport.dylib")
        core = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        pointer, number = ctypes.c_void_p, ctypes.c_uint64
        for library, name, gives, takes in (
            (core, "CFStringCreateWithCString", pointer, [pointer, ctypes.c_char_p, ctypes.c_uint32]),
            (core, "CFDictionaryCreateMutableCopy", pointer, [pointer, ctypes.c_long, pointer]),
            (core, "CFRelease", None, [pointer]),
            (report, "IOReportCopyChannelsInGroup", pointer, [pointer, pointer, *[number] * 3]),
            (report, "IOReportCreateSubscription", pointer,
             [pointer, pointer, ctypes.POINTER(pointer), number, pointer]),
            (report, "IOReportCreateSamples", pointer, [pointer] * 3),
            (report, "IOReportCreateSamplesDelta", pointer, [pointer] * 3),
            (report, "IOReportSimpleGetIntegerValue", ctypes.c_int64, [pointer, pointer]),
            (report, "IOReportChannelGetChannelName", pointer, [pointer]),
            (report, "IOReportChannelGetUnitLabel", pointer, [pointer]),
        ):
            function = getattr(library, name)
            function.restype, function.argtypes = gives, takes
        self._release = core.CFRelease
        group = core.CFStringCreateWithCString(None, b"Energy Model", 0x08000100)
        listed = report.IOReportCopyChannelsInGroup(group, None, 0, 0, 0)
        if not listed:
            raise SystemExit("this Mac does not count the energy of its parts")
        self._parts = core.CFDictionaryCreateMutableCopy(None, 0, listed)
        self._asked = report.IOReportCreateSubscription(
            None, self._parts, ctypes.byref(pointer()), 0, None
        )
        self._last = report.IOReportCreateSamples(self._asked, self._parts, None)

    def since(self) -> dict[str, float]:
        """Joules of each part since the last call."""

        report = self._report
        now = report.IOReportCreateSamples(self._asked, self._parts, None)
        between = report.IOReportCreateSamplesDelta(self._last, now, None)
        self._release(self._last)
        self._last = now
        spent: dict[str, float] = {}
        for each in self._python(between)["IOReportChannels"]:
            part = self._address(each)
            unit = str(self._python(report.IOReportChannelGetUnitLabel(part))).strip()
            name = str(self._python(report.IOReportChannelGetChannelName(part)))
            joules = report.IOReportSimpleGetIntegerValue(part, None) * self._UNITS.get(unit, 0.0)
            spent[name] = spent.get(name, 0.0) + joules
        self._release(between)
        return spent


@dataclass(frozen=True, slots=True)
class Drawn:
    """What the whole Mac has drawn, as the battery's own electronics count it.

    Once a second they add what it draws to a sum, and once a minute they tell the sum. The
    number for one moment that they also tell says little about a minute.
    """

    milliwatts: int
    """Added up,"""
    seconds: int
    """so many of them."""

    def since(self, before: Drawn) -> float:
        """Watts, as a mean over the time between."""

        return (self.milliwatts - before.milliwatts) / (self.seconds - before.seconds) / 1000


def drawn_so_far() -> Drawn | None:
    """``None``: this Mac has no battery that counts it."""

    told = subprocess.run(
        ["/usr/sbin/ioreg", "-rn", "AppleSmartBattery", "-d", "1"],
        capture_output=True, text=True, timeout=10, check=False,
    ).stdout
    found = [
        re.search(rf'"{name}"=(\d+)', told)
        for name in ("AccumulatedSystemLoad", "SystemLoadAccumulatorCount")
    ]
    if None in found:
        return None
    return Drawn(*(int(each.group(1)) for each in found if each))
