"""Videos of people beside whom a sensor lay, shown to the app's own code as a camera would."""

from __future__ import annotations

from collections.abc import Collection, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from cortex.scripts.camera_trial.finger import Contact, Truth, frame_times
from cortex.services.camera.breath import Breath
from cortex.services.camera.chest import FIFTHS
from cortex.services.camera.frames import NEARLY, Frame, Ring
from cortex.services.camera.reading import Trace
from cortex.services.camera.verbs import LOOK_AT_A_TIME
from cortex.services.camera.waves import Array


@dataclass(frozen=True, slots=True)
class Recording:
    """A video, and what a sensor on the body said meanwhile."""

    name: str
    """The person and when: ``1024 before`` the squats, or ``after`` them."""
    video: Path
    sensor: Path
    frames: Path
    """When each picture was taken."""

    def truth(self) -> Truth:
        return Truth(Contact.read(self.sensor, self.frames))


def recordings(folder: Path, without: Collection[str] = ()) -> list[Recording]:
    """Those that are somewhere in this folder with everything they need, less some people."""

    found = []
    for video in sorted(folder.rglob("*_FullHDwebcam_*.avi")):
        person, _, when = video.stem.split("_")
        frames = video.parent.parent / "meta" / f"{video.stem}.txt"
        sensor = video.parent.parent / "ppg" / f"{person}_{when}.PW"
        if person not in without and frames.exists() and sensor.exists():
            found.append(Recording(f"{person} {when}", video, sensor, frames))
    return found


def pictures(recording: Recording) -> Iterator[Frame]:
    """The video as the camera of a laptop would have delivered it: 640 x 480, 420v, and as
    many pictures a second as Cortex asks for. The video has thirty."""

    import av

    from cortex.services.camera.capture import PACE

    times, step = frame_times(recording.frames), round(30 / PACE)
    with av.open(str(recording.video)) as file:
        stream = file.streams.video[0]
        stream.thread_type = "AUTO"
        lane = _filter(stream, "format=nv12")
        last = -1.0
        for k, picture in enumerate(file.decode(stream)):
            if k >= len(times):
                return
            if k % step:
                continue
            lane.push(picture)
            luma, chroma = (np.frombuffer(p, np.uint8) for p in lane.pull().planes)
            last = max(float(times[k] - times[0]), last + 1e-4)
            yield Frame(last, luma.reshape(-1, 640)[:480], chroma.reshape(-1, 640)[:240])


def _filter(stream: Any, what: str) -> Any:
    import av

    graph = av.filter.Graph()
    lane = [graph.add_buffer(template=stream)]
    for each in what.split(";"):
        name, _, options = each.partition("=")
        lane.append(graph.add(name, options))
    lane.append(graph.add("buffersink"))
    for one, other in zip(lane, lane[1:], strict=False):
        one.link_to(other)
    graph.configure()
    return graph


def what_is_left(recording: Recording, keep: Path | None) -> dict[str, Array]:
    """The traces of a recording, from the app's own code, or as they were kept."""

    kept = None if keep is None else keep / f"{recording.name.replace(' ', '.')}.npz"
    if kept is not None and kept.exists():
        with np.load(kept) as told:
            return {key: told[key] for key in told.files}
    from cortex.services.camera.faces import Faces
    from cortex.services.camera.traces import Traces

    line, ring = Breath(), Ring()
    traces, begun = Traces(Faces(), watcher=line), 0.0
    for frame in pictures(recording):
        ring.put(frame)
        if frame.at - begun >= LOOK_AT_A_TIME - NEARLY:
            ring.window, begun = traces.add(ring.take(0.0, 0.0)), frame.at
    traces.add(ring.take(0.0, 0.0))
    drawn, trace = line.points(), traces.trace()
    if trace is None:
        raise SystemExit(f"no face was found in {recording.video.name}")
    left: dict[str, Any] = {
        "times": trace.times, "cells": trace.cells.astype(np.float32),
        "beside": trace.beside.astype(np.float32), "seen": trace.seen, "head": trace.head,
        "light": np.array(trace.light),
        "rises": np.zeros(0) if trace.rises is None else trace.rises,
        "drawn_at": np.array([point.at for point in drawn]),
        "drawn": np.array([np.nan if p.height is None else p.height for p in drawn]),
    }
    if kept is not None:
        kept.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(kept, **left)
    return left


def part(left: dict[str, Array], begin: float, end: float) -> Trace:
    """What is left of the frames between these two moments."""

    times, seen = left["times"], left["seen"]
    here, near = (times >= begin) & (times <= end), (seen >= begin) & (seen <= end)
    first = max(0, int(np.ceil((begin - times[0]) * FIFTHS)))
    rises = left["rises"][first : first + int((end - begin) * FIFTHS)]
    return Trace(
        times[here], left["cells"][here].astype(float), left["beside"][here].astype(float),
        seen[near], left["head"][near], rises if len(rises) else None, float(left["light"]),
    )
