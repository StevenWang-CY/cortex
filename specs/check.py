"""Check every model against what its first line promises.

    python check.py              what a pull request needs
    python check.py --all        also the wide models, for the schedule
    python check.py Undo_live    only these

The first line of each .cfg says "Must hold." or "Must break <property>." A
flaw that is no longer found is as much a failure as a promise that is broken:
it means the model has lost its teeth. A model that is too large to finish says
"As far as time allows": there it is enough that nothing has broken so far.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The last release whose jar does not change any more. The tag v1.8.0 is moved,
# and its jar replaced, by every commit to the master branch of tlaplus/tlaplus.
VERSION = "1.7.4"
URL = f"https://github.com/tlaplus/tlaplus/releases/download/v{VERSION}/tla2tools.jar"
SHA256 = "936a262061c914694dfd669a543be24573c45d5aa0ff20a8b96b23d01e050e88"
VIOLATIONS = {11: "deadlock", 12: "invariant", 13: "property"}


def tools() -> Path:
    """The pinned jar, fetched once and checked every time."""

    cache = Path(os.environ.get("TLA_TOOLS_DIR", Path.home() / ".cache" / "tla-tools"))
    jar = cache / f"tla2tools-{VERSION}.jar"
    if not jar.exists():
        cache.mkdir(parents=True, exist_ok=True)
        try:
            with urllib.request.urlopen(URL, timeout=60) as answer:
                partial = jar.with_suffix(".partial")
                partial.write_bytes(answer.read())
                partial.replace(jar)
        except OSError as error:
            sys.exit(f"cannot fetch {URL}: {error}\nFetch it by hand and put it at {jar}")
    found = hashlib.sha256(jar.read_bytes()).hexdigest()
    if found != SHA256:
        jar.unlink()
        sys.exit(f"tla2tools.jar has SHA-256 {found}, expected {SHA256}; it was deleted")
    return jar


def java() -> str:
    home = os.environ.get("JAVA_HOME")
    found = str(Path(home, "bin", "java")) if home else shutil.which("java")
    if not found:
        sys.exit("no Java found; set JAVA_HOME (8 or newer)")
    return found


def check(jar: Path, config: Path, workers: int, limit: int) -> bool:
    first = config.read_text().splitlines()[0]
    wanted = re.search(r"Must (hold|break (\w+))", first)
    if wanted is None:
        sys.exit(f"{config.name} does not say what it must do")
    spec = config.stem.split("_")[0] + ".tla"
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="tlc-") as states:
        command = [
            java(), "-XX:+UseParallelGC", "-cp", str(jar), "tlc2.TLC", "-lncheck", "final",
            "-metadir", states, "-workers", str(workers), "-config", config.name, spec,
        ]
        try:
            run = subprocess.run(command, cwd=HERE, capture_output=True, text=True, timeout=limit)
        except subprocess.TimeoutExpired as stopped:
            enough = "As far as time allows" in first
            out = stopped.stdout or b""
            seen = re.findall(r"([\d,]+) distinct states found", out if isinstance(out, str) else out.decode())
            print(
                f"  {'ok  ' if enough else 'FAIL'}  {config.stem:26} "
                f"stopped after {limit} s, {seen[-1] if seen else 'no'} states without a violation"
            )
            return enough
    seconds = time.monotonic() - started
    counts = re.findall(r"([\d,]+) distinct states found", run.stdout)
    depth = re.search(r"depth of the complete state graph search is (\d+)", run.stdout)
    size = f"{counts[-1] if counts else '?':>10} states  depth {depth[1] if depth else '?':>3}  {seconds:5.1f} s"
    broken = wanted[2]
    if broken is None:
        good, told = run.returncode == 0, "holds"
    else:
        named = re.search(rf"\b{broken}\b.* violated|Temporal properties were violated", run.stdout)
        good, told = run.returncode in VIOLATIONS and named is not None, f"breaks {broken}"
    print(f"  {'ok  ' if good else 'FAIL'}  {config.stem:26} {size}  {told if good else 'NOT ' + told}")
    if not good:
        print(run.stdout[-3000:], run.stderr[-1000:], sep="\n")
    return good


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("names", nargs="*")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--limit", type=int, default=None, help="seconds for one model")
    options = parser.parse_args()
    configs = sorted(HERE.glob("*.cfg"))
    if options.names:
        configs = [config for config in configs if config.stem in options.names]
    elif not options.all:
        configs = [c for c in configs if "For the schedule" not in c.read_text().splitlines()[0]]
    if not (HERE / "Traces.tla").exists():
        configs = [config for config in configs if config.stem != "UndoTrace"]
    jar = tools()
    started = time.monotonic()
    limit = options.limit or (3_600 if options.all else 300)
    results = [check(jar, config, options.workers, limit) for config in configs]
    print(f"{sum(results)} of {len(results)} as promised, {time.monotonic() - started:.0f} s")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
