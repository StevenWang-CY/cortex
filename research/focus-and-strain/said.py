"""For how long a person's own word holds.

    python said.py FOLDER

reads ``MouseTask_dataset.json.gz`` in that folder and writes what it finds into
``numbers.json``. 175 people said every hour at their own computer, for two weeks, how calm and
how pleasant they felt. Whatever is missing to both stands for "hard" here: an answer is hard if
it is among the hardest quarter of all that this person gave. So by chance one in four is.
"""

from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from focus import note

LATER = {
    "within two hours": (0, 2),
    "two to four hours later": (2, 4),
    "four to eight hours later": (4, 8),
    "the next day": (12, 32),
}


def answers(folder: Path) -> pd.DataFrame:
    with gzip.open(folder / "MouseTask_dataset.json.gz") as file:
        people = json.load(file)
    rows = [
        (person, given["time"] / 3_600_000, 100 - (said["arousal"] + said["valence"]) / 2)
        for person, told in people.items()
        for given in told.get("TaskData", {}).values()
        for said in [given["selfReportData"]]
    ]
    table = pd.DataFrame(rows, columns=["person", "hour", "tension"])
    table = table.drop_duplicates(["person", "hour"]).sort_values(["person", "hour"])
    group = table.groupby("person").tension
    # Whoever gave few answers, or always the same, has no hardest quarter.
    table = table[(group.transform("size") >= 25) & (group.transform("std") >= 3)]
    return table.assign(
        hard=table.groupby("person").tension.rank(pct=True) > 0.75,
        # A day begins at four in the morning where they live, two hours from Greenwich.
        day=((table.hour - 2) // 24).astype(int),
    )


def again(table: pd.DataFrame, least: float, most: float) -> list[float]:
    """How often an answer so many hours after a hard one is hard, and between where that lies in
    95 of 100 draws of people."""

    counts = []
    for _, given in table.groupby("person"):
        hours, days, hard = given.hour.to_numpy(), given.day.to_numpy(), given.hard.to_numpy()
        later = hours[None] - hours[:, None]
        pairs = (later > least) & (later <= most) & ((days[None] == days[:, None]) == (most <= 8))
        counts.append((pairs[hard][:, hard].sum(), pairs[hard].sum()))
    counted = np.array(counts)
    draws = np.random.default_rng(1).integers(0, len(counted), (2000, len(counted)))
    shares = counted[draws].sum(axis=1)
    low, high = np.quantile(shares[:, 0] / shares[:, 1], (0.025, 0.975))
    return [float(counted[:, 0].sum() / counted[:, 1].sum()), float(low), float(high)]


def main() -> None:
    table = answers(Path(sys.argv[1]))
    note("said", {
        "data": "Freihaut and Göritz",
        "people": table.person.nunique(),
        "answers": len(table),
        "hard": float(table.hard.mean()),
        "hard again": {name: again(table, *hours) for name, hours in LATER.items()},
    })


if __name__ == "__main__":
    main()
