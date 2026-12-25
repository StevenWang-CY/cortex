# Two small models

The simulator runs the real code through many random hours. These models do the
opposite: they leave almost everything out, and then a model checker tries *every*
order in which the rest can happen. What they find is at most a dozen steps long and
easy to read.

| Model | Question | Code it describes |
| --- | --- | --- |
| [`Undo.tla`](Undo.tla) | Can a change that was taken back still be there, or appear later? | `packages/countermand` |
| [`Floor.tla`](Floor.tla) | Can two Macs believe at the same moment that they may speak? | `cortex/link/{relay,floor}.py` |
| [`UndoTrace.tla`](UndoTrace.tla) | Does the real code do only what `Undo` allows? | recorded runs of it |

## Running them

```
make specs                         # what a pull request checks: a minute or two
python3 specs/check.py --all       # with the wide models; some take minutes
python3 specs/check.py Floor_ok    # one of them
```

You need Java 8 or newer. `check.py` fetches one pinned version of the TLA+ tools and
compares its fingerprint every time.

The first line of every `.cfg` says what has to happen. `Must hold` is a promise.
`Must break OneVoice` is a mistake put back on purpose, and it fails as well if the
checker no longer finds it: a model that cannot see a known mistake proves nothing.

| Mistake | What breaks |
| --- | --- |
| `Undo_flaw_a` An undo that arrives before its change is forgotten | something taken back is there |
| `Undo_flaw_b` The note about a change goes as soon as somebody has confirmed it | it is made twice |
| `Undo_flaw_c` Forgetting a note leaves no trace, and a clock is set back | it is made twice |
| `Undo_flaw_d` An undo is repeated only after a reconnect | it never ends |
| `Undo_flaw_e` "Kept" is told before it is safely written, and the power fails | something taken back is there |
| `Floor_flaw_sleep` The clock stops with the lid | two voices |
| `Floor_flaw_arrival` A loan is counted from when the answer arrives | two voices |
| `Floor_flaw_margin` No allowance for a slow clock | two voices |
| `Floor_flaw_yield` An answer from before stepping back still counts | two voices |
| `Floor_flaw_order` Letters may overtake each other | two voices |
| `Floor_flaw_restart` After a restart the relay believes its clock | two voices |
| `Floor_flaw_fence` The relay does not compare numbers | old news comes back |

## The code against the model

`witness.py` runs the real coordinator and the real participant in the simulator and
writes down every durable write and everything that appears on a screen. `UndoTrace`
asks whether each of these is a step that `Undo` allows. If one is not, the model or
the code is wrong, and `explain.py` shows where:

```
PYTHONPATH=. cortex/.venv/bin/python specs/witness.py 200 specs/Traces.tla
python3 specs/check.py UndoTrace > out.txt; python3 specs/explain.py out.txt specs/Traces.json
```

## What they leave out

`Undo` has one step for each participant, no consent, no expiry of the proposal and
no undo that fails and is tried again. It knows neither minutes nor days: how long the
word of a person holds, when the desk gives up, and when a participant lets go of a
change. `Floor` does not know where the person is, so it says that never two Macs speak,
not which one should. Limits, the logs and how they merge have no model. The simulator
covers all of that.

Both are small on purpose: two participants, two Macs, a handful of requests. That
finds mistakes in the rules. It does not prove the code.
