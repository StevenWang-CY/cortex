"""Where the face is, and its points, as Vision finds them.

Vision is part of macOS. It runs on this Mac, needs no permission and tells nobody.
"""

from __future__ import annotations

from typing import Any

import Foundation
import numpy as np
import objc
import Quartz
import Vision

from cortex.services.camera.boxes import Box
from cortex.services.camera.planes import F420V, plane_of
from cortex.services.camera.skin import Plane
from cortex.services.camera.urgency import Aside
from cortex.services.camera.waves import Array

REVISION, POINTS = 3, 76

CONFIDENT, SPREAD = 0.75, 0.6
"""Vision always answers with points, also for a piece of wall. But there it is less sure of
them, and they lie crowded in the middle of the box. Of 652 boxes on walls, furniture and
clothes none passed both, and each of 126 faces did."""


class VisionFailed(Exception):
    """Vision could not look at a picture. That is not the same as a picture of nobody."""


class Faces:
    """Vision, made ready for the length of one use. One thread at a time. If it cannot do its
    work, it raises :class:`VisionFailed`."""

    def __init__(self) -> None:
        self._find = Vision.VNDetectFaceRectanglesRequest.alloc().init()
        self._find.setRevision_(REVISION)
        self._mark = Vision.VNDetectFaceLandmarksRequest.alloc().init()
        self._mark.setRevision_(REVISION)
        self._mark.setConstellation_(Vision.VNRequestFaceLandmarksConstellation76Points)
        self._pictures: dict[tuple[int, ...], Any] = {}
        self._aside = Aside()

    def warm(self) -> None:
        """Load what Vision needs, on an empty picture. It takes a moment the first time, and
        the camera need not be on for it."""

        grey = np.full((480, 640), 128, np.uint8), np.full((240, 640), 128, np.uint8)
        self.find(*grey)
        self.points(*grey, Box(220, 140, 200, 200))

    def find(self, luma: Plane, chroma: Plane) -> list[Box]:
        """Every face in the frame, the largest first."""

        high, wide = luma.shape
        with objc.autorelease_pool():
            found = self._ask(self._find, luma, chroma)
            boxes = [_from_unit(face.boundingBox(), wide, high) for face in found]
        return sorted(boxes, key=lambda box: -box.width)

    def points(self, luma: Plane, chroma: Plane, box: Box) -> Array | None:
        """The 76 points of the face in this box, or ``None`` if there is no face in it."""

        high, wide = luma.shape
        with objc.autorelease_pool():
            unit = Quartz.CGRectMake(
                box.x / wide, 1 - (box.y + box.height) / high, box.width / wide, box.height / high
            )
            make = Vision.VNFaceObservation
            here = make.faceObservationWithRequestRevision_boundingBox_roll_yaw_pitch_(
                REVISION, unit, None, None, None
            )
            self._mark.setInputFaceObservations_([here])
            found = self._ask(self._mark, luma, chroma)
            marks = found[0].landmarks() if found else None
            if marks is None or marks.confidence() < CONFIDENT:
                return None
            region = marks.allPoints()
            if region is None or region.pointCount() != POINTS:
                return None
            held = region.normalizedPoints().as_buffer(POINTS)
            inside: Array = np.frombuffer(held, np.float64).reshape(POINTS, 2).copy()
        if np.ptp(inside[:, 0]) < SPREAD:
            return None
        inside[:, 0] = box.x + inside[:, 0] * box.width
        inside[:, 1] = box.y + (1 - inside[:, 1]) * box.height
        return inside

    def _ask(self, request: Any, luma: Plane, chroma: Plane) -> list[Any]:
        picture = self._picture(luma, chroma)
        handler = Vision.VNImageRequestHandler.alloc().initWithCVPixelBuffer_options_(picture, None)
        only_this = Foundation.NSArray.arrayWithObject_(request)
        self._aside.call(handler, b"performRequests:error:", only_this, None)
        # It leaves an empty list if it has found nobody, and nothing at all if it has failed.
        found = request.results()
        if found is None:
            raise VisionFailed
        return list(found)

    def _picture(self, luma: Plane, chroma: Plane) -> Any:
        """The planes in a buffer of macOS's own. There is one for each size, used again."""

        picture = self._pictures.get(luma.shape)
        if picture is None:
            high, wide = luma.shape
            shared: dict[Any, Any] = {Quartz.kCVPixelBufferIOSurfacePropertiesKey: {}}
            wrong, picture = Quartz.CVPixelBufferCreate(None, wide, high, F420V, shared, None)
            if wrong:
                raise MemoryError(f"macOS gave no picture of {wide} x {high}: {wrong}")
            self._pictures[luma.shape] = picture
        Quartz.CVPixelBufferLockBaseAddress(picture, 0)
        try:
            for index, plane in enumerate((luma, chroma)):
                view = plane_of(picture, index)
                view[: plane.shape[0], : plane.shape[1]] = plane
        finally:
            Quartz.CVPixelBufferUnlockBaseAddress(picture, 0)
        return picture


def _from_unit(box: Any, wide: int, high: int) -> Box:
    """Vision counts from the bottom left, in shares of the picture."""

    x, y, width, height = box.origin.x, box.origin.y, box.size.width, box.size.height
    return Box(x * wide, (1 - y - height) * high, width * wide, height * high)
