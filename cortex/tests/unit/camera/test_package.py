"""What the package brings with it, and what it leaves behind."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import cortex

ROOT = Path(cortex.__file__).parents[1]


def told(script: str) -> dict[str, object]:
    """What this script prints as JSON, in a Python of its own."""

    done = subprocess.run(
        [sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True, timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    found: dict[str, object] = json.loads(done.stdout.splitlines()[-1])
    return found


def test_importing_it_loads_nothing_of_macos_and_no_numpy_and_starts_nothing() -> None:
    """The daemon imports it when it starts. The camera is for later, or for never."""

    found = told(
        "import sys, threading, json, cortex.services.camera, cortex.services.camera.mac;"
        "print(json.dumps({'loaded': sorted({name.split('.')[0] for name in sys.modules}),"
        "'threads': threading.active_count()}))"
    )
    loaded = set(found["loaded"])  # type: ignore[call-overload]
    assert not loaded & {"numpy", "objc", "Foundation", "Quartz", "AVFoundation", "Vision"}
    assert found["threads"] == 1


def test_all_of_it_does_without_mediapipe_opencv_and_scipy() -> None:
    found = told(
        "import sys, json, importlib, pkgutil, cortex.services.camera as package\n"
        "of_macos = {'capture', 'faces', 'planes'}\n"
        "missing = []\n"
        "for module in pkgutil.iter_modules(package.__path__):\n"
        "    try:\n"
        "        importlib.import_module(f'{package.__name__}.{module.name}')\n"
        "    except ModuleNotFoundError:\n"
        "        missing.append(module.name)\n"
        "print(json.dumps({'loaded': sorted({name.split('.')[0] for name in sys.modules}),"
        "'missing': sorted(set(missing) - of_macos)}))"
    )
    assert found["missing"] == []
    loaded = set(found["loaded"])  # type: ignore[call-overload]
    assert "numpy" in loaded
    assert not loaded & {"mediapipe", "cv2", "scipy", "matplotlib", "PIL", "sounddevice"}


def test_it_writes_no_file_and_calls_nobody() -> None:
    """All three verbs, from the first picture to the answer, under the eyes of Python."""

    found = told(
        "import asyncio, json, sys, threading\n"
        "from cortex.services.camera import Camera\n"
        "from cortex.tests.unit.camera.double import FakeFacts, FakeHardware, Life, Scene\n"
        "seen, watching = [], False\n"
        "def hook(event, args):\n"
        "    if not watching: return\n"
        "    if event == 'open' and set(str(args[1])) & set('wax+'): seen.append(str(args[0]))\n"
        "    if event.split('.')[0] in {'socket', 'subprocess', 'urllib', 'ftplib', 'smtplib'}:\n"
        "        seen.append(event)\n"
        "    if event in {'os.system', 'os.mkdir', 'os.rename', 'os.remove', 'os.posix_spawn'}:\n"
        "        seen.append(event)\n"
        "async def main():\n"
        "    global watching\n"
        "    camera = Camera(FakeFacts(), Life(), hardware=FakeHardware(Scene(frames=700, then='lid')))\n"
        "    watching = True\n"
        "    said = [await camera.there(), type(await camera.look(42)).__name__]\n"
        "    told = []\n"
        "    said.append(type(await camera.follow(told.append)).__name__)\n"
        "    said.append(await camera.stop())\n"
        "    watching = False\n"
        "    print(json.dumps({'seen': seen, 'said': said, 'told': len(told) > 5}))\n"
        "sys.addaudithook(hook)\n"
        "asyncio.run(main())\n"
    )
    assert found["said"] == ["there", "Reading", "Followed", True] and found["told"]
    assert found["seen"] == []
