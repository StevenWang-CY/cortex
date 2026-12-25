"""Which camera is opened: the built-in one, or the one that was chosen, and never a phone."""

from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any

import pytest

from cortex.services.camera import cameras
from cortex.services.camera.cameras import Found, choose, of_a_phone

BUILT_IN = "AVCaptureDeviceTypeBuiltInWideAngleCamera"
EXTERNAL = "AVCaptureDeviceTypeExternal"


class Device:
    """What AVFoundation says of one camera."""

    def __init__(
        self, name: str, *, kind: str = BUILT_IN, model: str = "FaceTime HD Camera",
        phone: bool | None = False,
    ) -> None:
        self._name, self._kind, self._model = name, kind, model
        if phone is not None:
            self.isContinuityCamera = lambda: phone

    def uniqueID(self) -> str:  # noqa: N802 - the names are those of macOS
        return f"id of {self._name}"

    def localizedName(self) -> str:  # noqa: N802
        return self._name

    def deviceType(self) -> str:  # noqa: N802
        return self._kind

    def modelID(self) -> str:  # noqa: N802
        return self._model


MACBOOK = Device("MacBook Air Camera")
DESK = Device("Studio Cam", kind=EXTERNAL, model="UVC Camera VendorID_1 ProductID_2")
PHONES = {
    "one that says so": Device("Somebody’s Camera", kind=EXTERNAL, model="x", phone=True),
    "one that passes for a camera of the Mac": Device("Somebody’s Camera", phone=True),
    "an old macOS that cannot say, by its name": Device("Somebody’s iPhone", phone=None),
    "an old macOS that cannot say, by its model": Device("Rear", model="iPhone17,1", phone=None),
    "its view of the desk": Device(
        "Somebody’s Desk View Camera", kind="AVCaptureDeviceTypeDeskViewCamera", model="x"
    ),
    "a tablet": Device("Camera", model="iPad14,5"),
    "one whose kind is a phone’s": Device("C", kind="AVCaptureDeviceTypeContinuityCamera"),
}


@pytest.fixture
def there(monkeypatch: pytest.MonkeyPatch) -> list[Device]:
    """The cameras of this Mac, in the order in which macOS lists them."""

    listed: list[Device] = []

    class Discovery:
        @staticmethod
        def discoverySessionWithDeviceTypes_mediaType_position_(  # noqa: N802
            kinds: list[str], media: str, position: int
        ) -> Any:
            assert (media, position) == ("vide", 0)
            wanted = [device for device in listed if device.deviceType() in kinds]
            return SimpleNamespace(devices=lambda: wanted)

    macos = SimpleNamespace(
        AVCaptureDeviceTypeBuiltInWideAngleCamera=BUILT_IN,
        AVCaptureDeviceTypeExternal=EXTERNAL,
        AVMediaTypeVideo="vide",
        AVCaptureDevicePositionUnspecified=0,
        AVCaptureDeviceDiscoverySession=Discovery,
    )
    monkeypatch.setitem(sys.modules, "AVFoundation", macos)
    return listed


def test_it_is_the_built_in_one_wherever_it_stands_in_the_list(there: list[Device]) -> None:
    for order in ([MACBOOK, DESK], [DESK, MACBOOK], [*PHONES.values(), DESK, MACBOOK]):
        there[:] = order
        assert choose(None) is MACBOOK


def test_somebody_who_has_chosen_another_gets_that_one(there: list[Device]) -> None:
    there[:] = [MACBOOK, DESK]
    assert choose(DESK.uniqueID()) is DESK


def test_if_the_chosen_one_stays_at_the_desk_the_built_in_one_is_there(there: list[Device]) -> None:
    there[:] = [MACBOOK]
    assert choose(DESK.uniqueID()) is MACBOOK


def test_nobody_has_chosen_one_and_there_is_none_built_in(there: list[Device]) -> None:
    """Then it is for the person to say which: a camera on the desk may look anywhere."""

    there[:] = [DESK]
    assert choose(None) is None


@pytest.mark.parametrize("sign", PHONES)
def test_a_phone_is_never_taken(sign: str, there: list[Device]) -> None:
    phone = PHONES[sign]
    there[:] = [phone]
    assert of_a_phone(phone)
    assert choose(None) is None
    assert choose(phone.uniqueID()) is None  # not even if it was chosen
    assert cameras.cameras() == []


def test_a_camera_of_a_mac_is_no_phone() -> None:
    assert not of_a_phone(MACBOOK) and not of_a_phone(DESK)


def test_a_person_can_choose_from_all_the_others(there: list[Device]) -> None:
    there[:] = [DESK, PHONES["a tablet"], MACBOOK]
    assert cameras.cameras() == [
        Found("id of MacBook Air Camera", "MacBook Air Camera", True),
        Found("id of Studio Cam", "Studio Cam", False),
    ]
