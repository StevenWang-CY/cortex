"""A picture in the memory of macOS, as numpy sees it."""

from __future__ import annotations

from typing import Any

import numpy as np
import Quartz

from cortex.services.camera.skin import Plane

F420V = 0x34323076
"""Brightness for every pixel and colour for every four, as a Mac's camera delivers it."""


def plane_of(picture: Any, index: int) -> Plane:
    """A view of one plane, not a copy. It is good while the picture is locked."""

    stride = Quartz.CVPixelBufferGetBytesPerRowOfPlane(picture, index)
    rows = Quartz.CVPixelBufferGetHeightOfPlane(picture, index)
    begin = Quartz.CVPixelBufferGetBaseAddressOfPlane(picture, index)
    view: Plane = np.frombuffer(begin.as_buffer(stride * rows), np.uint8)
    return view.reshape(rows, stride)
