"""Show the record at which TLC stopped following a run: explain.py <TLC output> Traces.json"""

import json
import re
import sys

told = open(sys.argv[1]).read()
if "Deadlock reached" not in told:
    sys.exit("every run is a behaviour of the spec")
run = int(re.findall(r"run = (\d+)", told)[-1])
line = int(re.findall(r"line = (\d+)", told)[-1])
steps = json.load(open(sys.argv[2]))[run - 1]
print(f"run {run}: the spec follows {line - 1} of {len(steps)} records and has no such step as the next one")
for number, step in enumerate(steps[: line + 1], start=1):
    if number < line - 12:
        continue
    state = "  ".join(f"{p}: {step['phase'][p]}{'' if step['there'][p] == 'no' else ' (' + step['there'][p] + ')'}" for p in step["phase"])
    print(f"{'>>>' if number == line else '   '} {number:3} {step['do']:15} {step['p']:7} desk: {step['desk']:10} {state}")
print("\nwhat the spec believed right before:")
print(re.sub(r"\n+", "\n", told[told.rindex("State ") :].split("\n", 1)[1])[:900].split("\n\n")[0])
