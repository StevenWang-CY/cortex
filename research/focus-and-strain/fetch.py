"""Fetch both sets of data into a folder: 140 MB, no account, no form.

    python fetch.py FOLDER

If the connection breaks, it goes on where it stopped, also when it is started again. Each
file is checked against the sum that Zenodo gives for it.
"""

from __future__ import annotations

import hashlib
import sys
import time
import urllib.request
from pathlib import Path

FILES = {
    # Name: the record at Zenodo, bytes, and the MD5 sum it gives.
    "RLKWiC.zip": (11059573, 88_193_810, "9d3f9e65ec4dd2d31c70c36d82aaac46"),
    "MouseTask_dataset.json.gz": (6559329, 51_612_461, "946d0c2c93c6200e66d295df36d76678"),
}
TRIES = 30


def fetch(name: str, record: int, size: int, into: Path) -> None:
    url = f"https://zenodo.org/api/records/{record}/files/{name}/content"
    part = into / f"{name}.part"
    for attempt in range(TRIES):
        have = part.stat().st_size if part.exists() else 0
        if have == size:
            break
        rest = urllib.request.Request(url, headers={"Range": f"bytes={have}-"})
        try:
            with (
                urllib.request.urlopen(rest, timeout=60) as reply,
                part.open("ab" if reply.status == 206 else "wb") as file,
            ):
                while block := reply.read(1 << 20):
                    file.write(block)
                    print(f"\r{name}: {file.tell() / size:.0%}", end="", flush=True)
        except OSError as error:
            print(f"\n{name}: {error}. Once more in a moment.")
            time.sleep(min(60, 2**attempt))
    print()


def main() -> None:
    into = Path(sys.argv[1])
    into.mkdir(parents=True, exist_ok=True)
    for name, (record, size, md5) in FILES.items():
        target, part = into / name, into / f"{name}.part"
        if target.exists():
            continue
        fetch(name, record, size, into)
        if hashlib.file_digest(part.open("rb"), "md5").hexdigest() != md5:
            part.unlink()
            raise SystemExit(f"{name} did not arrive whole. Start again.")
        part.rename(target)
    print("Everything is there.")


if __name__ == "__main__":
    main()
