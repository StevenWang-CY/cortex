# countermand

Undo for the end that receives the call.

An agent asks a browser to open a page. The request is held up on its way, and the
agent changes its mind. The undo overtakes the request, finds nothing to undo, and says
so. Then the request arrives, and the page opens.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../docs/pictures/undo-mistake-dark.svg">
  <img src="../../docs/pictures/undo-mistake.svg" width="760" alt="An agent asks a browser to open a page, and then to undo that. The undo arrives before the request, and the answer is that nothing is left of it. Then the request arrives, and the browser opens the page.">
</picture>

The end that makes the calls cannot prevent this, however well it keeps its books. The
end that receives them can. It writes the undo down although there is nothing to undo
yet, and refuses what comes under that name from then on, however late it comes.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../docs/pictures/undo-dark.svg">
  <img src="../../docs/pictures/undo.svg" width="760" alt="The same. The browser remembers the undo, and when the request arrives, it does not open the page.">
</picture>

Distributed transactions know this as the
[empty rollback](https://seata.apache.org/docs/user/mode/tcc/). Here it is a small
library in Python and TypeScript, with nothing to run beside it and nothing to depend on.

## In a script or an agent

There, the receiving end is the code behind a tool. A `Ledger` stands in front of it and
keeps one file. About each kind of change it has to know four things:

```python
from countermand import Ledger

with Ledger("effects.db") as ledger:

    @ledger.effect("open-ticket")
    class OpenTicket:
        def do(self, args, key):              # make it, and leave the key on it
            return tracker.open(args["title"], label=key)

        def find(self, args, key):            # what has this key made, if anything?
            return tracker.find_open(label=key)

        def still_mine(self, ticket):         # or has somebody worked on it since?
            return not tracker.comments(ticket)

        def undo(self, ticket):
            tracker.close(ticket)

    done = ledger.do("open-ticket", {"title": "Disk is full"}, key="run-42/step-3")
    print("opened", done.receipt)

    for step in ledger.undo("run-42"):        # from the newest step back to the oldest
        print(step.key, step.phase, step.trouble)
```

Keys are paths. `run-42/step-3` lies in `run-42`, and whoever takes back `run-42` takes
back all that lies in it. A step ends as `undone`, or as `left` because somebody has
changed it since. If it could not be taken back, it says so in `trouble`. Ask again then,
as often as you like.

Asked again with the same key, `do` gives the same answer and changes nothing. What was
taken back is not done again: `do` raises `TakenBack`, in every thread and after every
restart. So a cancelled agent stops at its next step:

```python
for call in agent.calls():
    try:
        done = ledger.do(call.tool, call.args, key=f"{run}/{call.id}")
    except TakenBack:
        break
    except Exception as error:                # nothing is there, but it may still arrive
        agent.hears(call.id, error)
    else:
        agent.hears(call.id, done.receipt)
```

Cancel from another thread, or from a signal handler in the middle of a step. The wish is
written down at once, and the step at hand is taken back as soon as it is through.

If a call ends in an error, for example a timeout, the ledger asks `find`. If the change is
there, `do` returns as if nothing had happened. If not, it may still arrive. Then `do`
raises, the step stays `open`, and whoever asks for it next, to do or to undo it, looks
again. The same goes for a process that died. The next one can finish what somebody had
asked for, once it has its effects:

```python
for step in ledger.records():
    if step.wanted_back:
        ledger.undo(step.key)
```

A change that **replaces** something has to know what was there. Such an effect has one
more method, `prepare`. It looks and touches nothing. What it returns is on the disk
before `do` is called, and `do` and `find` get it instead of the arguments:

```python
@ledger.effect("set-priority")
class SetPriority:
    def prepare(self, args, key):
        return {**args, "before": tracker.priority(args["ticket"]), "label": key}

    def do(self, change, key):
        tracker.set_priority(change["ticket"], change["priority"], add=key)
        return change

    def find(self, change, key):
        return change if key in tracker.labels(change["ticket"]) else None

    def still_mine(self, change):
        return tracker.priority(change["ticket"]) == change["priority"]

    def undo(self, change):
        tracker.set_priority(change["ticket"], change["before"], remove=change["label"])
```

## What it promises

1. What was made is not made again, however often it is asked for.
2. Undone means gone, and it stays gone.
3. What it says is true. "I cannot tell" is an answer, a guess is not.
4. What somebody else has changed since stays as it is.
5. The process may die at any line. The next one settles what was open by looking, and
   everything that was answered is still known.

## Between two processes

Where the one who decides and the one who acts are two processes, commands and answers
get lost, doubled and overtaken. Then these do the work, and no `Ledger` is involved:

| Module | What it is |
| --- | --- |
| `countermand.participant` | The end that receives the call: write down, act, look, write down what was seen together with the report, send. |
| `countermand.journal` | What it remembers, as a pure state machine. The rules are explained there. |
| `countermand.coordinator` | What the end that makes the calls may conclude from the reports, as pure functions. |
| `ts/src/participant.ts`, `journal.ts` | The two at the top again, for a browser or an editor. |
| `countermand.lab` | A small laboratory that runs all of them under crashes, delays and duplicates. |

A participant keeps more promises than a ledger. It tries a step once, and if it cannot
tell what came of that, it says so. A report is repeated until it is heard, or until the
question itself is settled. An undo uses what the participant wrote down itself, never
what a command claims. And an undo that nobody asked for takes nothing that a person is
using.

If a person did ask, it does. But commands can take long to arrive, and after ten minutes
nobody knows what they would say now. So an undo says when it was asked for, and one that
is older leaves alone what is in use. For that, both ends have to read the same wall clock.

A command brings the name of its step, a permission that ends, a fingerprint of what may
be done, and its **place**: when it was given, on a clock of the sender's process that
never goes back. A participant forgets a step once its story and its permission are over.
By their places it still tells what is new from what it has forgotten, whatever the wall
clock says.

The sender says when a change is kept for good. If it never does, the participant looks
after the change for as long as the command to make it said, and then throws the way back
away. It does not forget that the change was made: whoever asks for it after that hears,
for as long again, that it was left as it is. The same is true of a change that was left in
place because somebody uses it. "There was nothing to take back" is only said where there
was nothing.

The smallest whole participant is in [`tests/room.py`](tests/room.py), in TypeScript in
[`ts/test/room.ts`](ts/test/room.ts). [Cortex](https://github.com/StevenWang-CY/cortex) has
one in every browser and every editor window that it may change something in, and the
coordinator in the program that asks for it.

## What it does not do

- It is no better than its effects. If `do` does not leave the key where `find` can see
  it, in the very same act, a crash between the two leaves something behind that nobody
  will find. The ledger tries this out once for each kind of effect, and raises if `find`
  does not see what was made a moment ago.
- After a timeout or a crash, a request may still be under way and arrive when `find` has
  already looked. Then another `do` makes a second one, and an undo has to be asked for
  again. If the other side takes an idempotency key, give it the key.
- Between the last look and the undo somebody can still change something, and that is
  lost. If the other side can undo "unless it has changed", use it.
- It does not know which step rests on which. The undo of a run goes on past a step that
  has to stay. If somebody has put a file into a folder that an earlier step has made,
  `still_mine` of that folder has to say no.
- Others see a change before it is undone. This is a saga, not a transaction.
- One process holds a ledger at a time. Its threads take turns, one whole step each, so
  every call to the other side needs a time limit. Fork before you open it. An async
  program calls it with `asyncio.to_thread()`.
- Nothing is answered before it is on the drive. On a Mac that takes ten to thirty
  milliseconds for a step. The ledger keeps a line for each step, for good: begin a new
  file when nothing in the old one has to be undone any more.
- Beside `effects.db` there is `effects.db.lock`, and after a crash there can be
  `effects.db-journal`. It belongs to the file, so move or copy the two together.

## Beside other tools

- **Workflow engines** make the end that calls survive a crash, and then rely on the other
  end. [Temporal](https://docs.temporal.io/activity-definition) "recommends that Activities
  be idempotent", and [Restate](https://docs.restate.dev/guides/sagas) says "you need to
  make sure compensations are idempotent". This library is a way to do that, and to cope
  with a compensation that comes too early.
- **Idempotency keys** keep a repeated request from being carried out twice. They know
  nothing of an undo that comes before its request. Use both.
- **MCP.** A client whose response breaks off
  [has to send the request again](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
  under a new id. So a tool that changes something needs a key among its arguments, and
  somebody who remembers it.
- **git, snapshots and sandboxes** put everything back at once, and with it what others
  have done since. A ticket, a message or an open tab is in none of them.

## How it was tested

**Random stories.** Messages are lost, doubled and reordered, disks refuse to write, effects
fail, clocks are set, somebody uses what was made, and the process dies before or after any
write. A story that breaks a promise is shortened to the few events that matter. Cortex plays
the same participant against its real coordinator in `cortex/tests/simulation`. In an earlier
version of itself, without this library, it found three mistakes of this kind: with an undo
at a random moment, and nothing else going wrong, 91 of 200 stories ended badly
([ADR 0010](../../docs/adr/0010-an-undo-may-arrive-first.md)).

**Planted mistakes.** Each rule is taken out on purpose, one at a time. If the stories did
not notice, they would prove nothing:

| Without this rule | they find |
| --- | --- |
| An undo that finds nothing is written down | something that was said to be gone is there |
| What is forgotten leaves its place behind | a change that is made once more |
| The place counts, not the time at which a permission ended | a new change that is refused, because a clock was wrong before |
| An error means that nobody knows | something that was said to have failed is there |
| Whoever remembers nothing answers with the highest number | two answers under one number |
| An undo that nobody asked for leaves alone what is in use | it goes under somebody's hands |
| The word of a person holds for ten minutes, no longer | the same, long after they had asked for it |
| Whoever has just asked is heeded | something that stays although they said that it should go |
| What is not looked after any more is known to have been made | "there was nothing", about something that is there |
| What was left in place is known after everybody has heard of it, too | the same |
| What is over is forgotten | a memory that grows for ever |

**Every order.** [`specs/Undo.tla`](../../specs/Undo.tla) is a small model of the rules. A
model checker goes through every order of events for one change in two places, and recorded
runs of the code are held against it. That finds mistakes in the rules. It does not prove
the code.

**Shared stories.** `contracts/participant` holds short stories that the Python and the
TypeScript participant, and both extensions of Cortex, have to end alike.

**Real kills.** A process that uses a ledger is killed with `SIGKILL` at every point of a do
and an undo, and at random moments in between. Then its file is opened again and compared
with a real folder. A power cut was not tried. That part rests on SQLite and on
`F_FULLFSYNC`.

```
pytest packages/countermand/tests
cd packages/countermand/ts && pnpm install && pnpm check && pnpm test
```

Python 3.11 or newer, standard library alone. All of this was run on macOS. Linux has what a
ledger needs, but it was not tried there, and Windows does not have it. Alpha, MIT licensed,
and not published on an index.
