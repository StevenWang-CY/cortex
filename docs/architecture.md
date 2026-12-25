# Architecture

Cortex is one app and two extensions. In the app there is a daemon, which remembers and decides
everything, and a window, which draws what the daemon tells it. The extensions say what is open
in the browser and the editor, make the changes that somebody has agreed to, and take them back.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="pictures/architecture-dark.svg">
  <img src="pictures/architecture.svg" width="760" alt="The extension in the browser and the one in each window of VS Code talk to Cortex over a WebSocket on this Mac. The browser also starts Cortex, through a small program called CortexNativeHost. Cortex is one process, with the window and the daemon in it. Outside this Mac it talks to your relay, which passes sealed letters on to your other Mac, and to Claude.">
</picture>

The window is a client of the daemon like the two extensions and hears the same messages, but
without a socket. Which ones there are is in [Interfaces](interfaces.md). An extension does not take
whoever answers at the port for Cortex: first each side proves that it knows the key of this Mac, and
neither says it. `make app` starts the app from source, and `make dev` the daemon alone.

## One suggestion, from beginning to end

A path on this page that does not begin with `cortex/` begins in `cortex/services/`.

1. You open a file. The extension in the editor says so, and `reception.py`, where every message
   arrives, hands it to `context_engine/programs.py`.
2. Every ten seconds, while you are there, `suggesting/suggestions.py` asks the program in front
   what it shows, and gives the answer to the four rules in `noticing/rules.py`.
3. One of them notices something, for example an error that has stayed in sight for eight minutes
   of work. It brings one step along that can be taken back: the page about this error.
4. `suggesting/gate.py` knows whether anything may be said now: no pause, no call, which
   `surroundings.py` can tell, room below the limit, ten minutes since the last time.
   `suggesting/moment.py` waits for a good moment, when you save or your hands rest.
   `eval/helpfulness.py` remembers what you did not want.
5. If it is an error or a hard problem, and you have allowed that, `suggesting/writer.py` asks Claude
   for a better step and better words, and waits eight seconds at most. Its answer is checked like
   anything a stranger has written, and then step 2 is done once more: it may be over by now.
6. `intervention_engine/manifest.py` writes the step as a list of exactly what would be done, with
   a digest over it. `intervention_engine/transaction.py`, the coordinator, puts it on the disk.
7. Then `suggesting/card.py` shows it. `presentation/suggestion.py` makes one document of it,
   words included. The window, the popup and the panel in the editor draw that document and add
   nothing.
8. You press the button. The press names the digest of what was on the screen, and the coordinator
   makes one permission of it, for exactly that. `suggesting/messenger.py` takes the command to the
   program that has the file or the tab.
9. The extension writes down what it is about to do, does it, looks, and reports. The card says
   that it is done when the report is there, and not before.
10. For five minutes *Undo* leads back. It is repeated until the extension has answered. After that
    the change is yours, and everybody forgets how to take it back.

## Who owns what

Each thing that Cortex remembers has one owner. Whoever wants to change it calls the owner, and
whoever wants to know asks it: nobody keeps a copy. The owners do not know each other. That a pause
reaches the camera, the card and the drawing of the day is written in one place, `parts.py`. What has
to do with Claude is joined in `about_claude.py`, and in which order everything is erased, here and
on your other Macs, stands in `erasing.py`.

| Owner | What it remembers | Where |
| --- | --- | --- |
| `keeping/settings.py` | what you have chosen | database |
| `keeping/quiet.py` | the pause and *Not now*, and so whether it is quiet at this moment | database, and the link if there is one |
| `keeping/goals.py` | your goal, and the fifty before it | database |
| `keeping/day.py` | when you were at this Mac, and when Cortex spoke | database, a row for each day |
| `keeping/sessions.py` | the session that goes on, and those that are over | a file for each |
| `keeping/today.py` | nothing: it says when your day began, and makes the document of it out of the others | |
| `context_engine/programs.py` | which window is in front, and what it shows | memory |
| `context_engine/known.py` | what macOS has said of a program that stands in no table: whether it is a browser or an editor | memory |
| `surroundings.py` | since when something listens to a microphone, and when you spoke last | memory |
| `following/`, with `estimate/` | how long you stay with one thing, where you were with a goal, and what a usual day of yours is like | database, tables of their own |
| `keeping/rows.py`, `handoff.py` | what you could pick up, here and from your other Macs | memory |
| `looking.py`, with `camera/` | who has the camera, and for how long | memory |
| `watching/watching.py` | when the camera is open while somebody works, and why it is not | memory |
| `watching/sight.py`, with `screens.py` | what the camera saw of them: a row for each five minutes, and where their screens are | database, a table of its own; the screens in memory |
| `watching/question.py` | when they were asked how it was, and when they may be asked again | database |
| `watching/learning.py`, with `learner.py` | what their answers have taught. It is worked out anew from the rows, whenever there is another answer. | memory |
| `eval/helpfulness.py`, `suggesting/breaks.py` | what was said, what became of it, and when a break is due | database |
| `intervention_engine/transaction.py` | every suggestion, from the offer to its end | database |
| `consent/ladder.py` | which kinds of steps may be offered, and what you have taken back | database |
| `suggesting/card.py` | what is being said now. There is one place for it, so never two things at once. | memory |
| `claude.py`, with `llm_engine/` | how Claude is asked, and what came of it the last time | Keychain, database |
| `asking.py` | the requests to Claude that you read before they go | memory |
| `cortex/storage/went_store.py` | what went to Claude in the last seven days, and what came back | database |
| `cortex/link/service.py`, with `limits.py` | what your Macs share, and both limits, also on a single Mac | database and Keychain |
| `erasing.py` | which day is to go, until it has gone from everywhere | database |
| `keeping/forgetting.py` | what was erased, and which browsers and editors have still to do the same | database |
| `diagnostics.py` | the last hundred things that happened | memory |

## Changes that can be taken back

Only the program that makes a change can know what became of it. So each browser and each editor
window is a *participant*. It writes down what it will do and how to take it back, then does it, and
answers from its own notes, never from what a command claims. What you have made your own since, it
leaves alone. The coordinator in the daemon decides, and believes nothing that nobody has reported: a
step without a report is one of which "nobody can tell". Messages may be lost, doubled or overtake
one another. An undo that arrives before its change is remembered, and the change is refused when
it comes.

The protocol is a library of its own, [`countermand`](../packages/countermand/README.md), in Python
and TypeScript. Why it is like that is in [ADR 0010](adr/0010-an-undo-may-arrive-first.md), and
[`contracts/participant`](../contracts/participant/README.md) has the stories that every participant
has to end alike.

## Several Macs

Each Mac has a log that it alone writes, and the others read it through a relay, sealed. What they
share is one value that merges with itself in any order, so a Mac can be away for a month, and
nobody has to come first. Two things cannot be merged: who may speak, and what is left of a limit.
The relay lends these out for a time, counted so that neither a closed lid nor a wrong clock makes
two of one.

In `cortex/link/` everything is decided without a clock, a socket or a disk, and a thin shell adds
the three. That is why a simulator can run the very same code. All of it is in
[Linked Macs](linked-macs.md).

## Which clock for what

`cortex/application/clock.py` has three in one object. It is handed to whoever needs the time, so that
a test can play it.

| Clock | For | Because |
| --- | --- | --- |
| `unix_ms` | when something was: for people, and on the disk | Anybody can set it. So it never says how long something took. |
| `monotonic_ns` | how long something takes, and what came first, within one process | It stands still while the Mac sleeps. |
| `continuous_ns` | whatever a person or another Mac relies on: a pause, the right to speak | It goes on while the lid is closed. |

What must neither come too early nor be put off goes by two of them, and the stricter one counts.
Old days are thrown away only when `keeping/right_time.py` believes the clock on the wall.

## What is on the disk

Nearly everything is in one SQLite file, and one thread opens it (`cortex/storage/database.py`). Its
form has a number, and before an update changes it there is a copy. The order is always the same:
**keep, then send, then tell.** An offer is on the disk before the card shows it, a permission is
used up there before a command leaves, a report before it is answered, and a pause before anybody
reads of it. Such a write also survives a power cut in the next moment. The line of the day does not
need that, and may lose its last minutes.

If the disk is full, Cortex goes on, says so, and writes later what is missing
(`cortex/storage/unwritten.py`). Only a change that nobody would know of after a crash is not made,
and none is taken back, before there is room, and the card says why.

To erase everything, each owner holds still, the rows go, the owner forgets, and the file is written
anew (`cortex/storage/maintenance.py`). Of a single day each owner takes out what was then, one after the
other. So that the day is to go is written down first, and the next start brings it to an end
(`cortex/services/erasing.py`).

What is kept, and for how long, is in [Privacy](privacy.md).

## Starting, resting, stopping

**Starting.** The two ports come first, 9472 for HTTP and 9473 for the WebSocket. Whoever finds them
taken knows that Cortex runs already, and touches nothing. Then the database is opened, the owners
take up what they have written down, and whatever the last process left half done is marked to be
undone. Only now are the browser and the editor let in, and the loops begin. Nothing waits for the
network, the Keychain or the camera.

**Two at once.** Whoever opens a second one gets the window of the first, and the second goes. If
there is none to get, because the first is an older version, has no window or hangs, the second says
so and offers to have it quit. It ends only the one that listens on these ports and belongs to this
account, and begins as soon as that is gone (`cortex/libs/utils/daemon_process.py`).

**Resting.** The Mac is asked and never listened to, so nothing of Cortex wakes up when you type.
Whoever has to look does it every ten seconds, or every thirty while nobody is there, and all of
them at the same moment (`cortex/application/pace.py`). While something private is to be seen, the
day, a card or a request to Claude, Cortex looks every five seconds whether others can see it too.
`cortex/tests/integration/test_rest_is_rest.py` counts the timers, so that it stays like that.

What that costs was measured with `proc_pid_rusage` on 24 December 2026, for a minute or two each, on
a MacBook with an M4 and macOS 15.6. It ran on its battery in Low Power Mode, in which every share of
a core is larger than at the plug, and everything was drawn off the screen. With a browser and an
editor connected the app took 0.1 % of one core while somebody typed, whether its window was open or
closed, and 0.06 % while nobody was there. By itself, with nobody there, it took 0.03 %. The extension
in the browser took 0.03 % with a new tab open, and the one in the editor 0.02 %.

macOS counted one wakeup a second while somebody typed, one in two seconds while nobody was there, and
one in eight for the app by itself. More than half of those while somebody typed were no timers but
answers of macOS, to what Cortex asks it in about fifteen short moments a minute.

**Falling asleep.** macOS waits for two seconds, in which a linked Mac tells the others how long you
were here and what is open, and gives back the right to speak.

**Stopping.** It takes fifteen seconds at most, one step after the other, and the next one also if one
fails: the camera, the loops, what is not on the disk yet, a goodbye to the other Macs, the
connections, and last the database. The two ports are given back after all of that, so nobody else can
answer there for a Cortex that is still ending. A change that is just being made is taken back, because
nobody would see it through. One that was finished stays, and can still be undone after the next start.

## Layers and folders

Each layer uses those above it in this table, and none below.

| Folder | What is in it |
| --- | --- |
| `cortex/application` | clocks, tasks and their ends, the common beat |
| `cortex/libs` | the form of every message and document (`schemas`), what the daemon wants of its surroundings (`ports`), settings, the design, small tools |
| `cortex/storage` | the database, its migrations, copies, erasing |
| `cortex/link` | linked Macs, and the relay |
| `cortex/services` | the daemon: `runtime_daemon.py` begins and ends it, `parts.py` joins the owners, `api_gateway` has the ports, `presentation` the words |
| `cortex/apps` | what people see: `desktop_shell`, `browser_extension`, `vscode_extension`, and `shared`, which the two extensions have in common |

`cortex/tests/unit/test_module_boundaries.py` reads every import. It fails if anything uses a layer
below its own, or the core of the link a clock, a socket or a disk.

Beside them is `cortex/scripts`, where everything is built, generated and checked. Outside `cortex/`
there are `packages/countermand`, `relay` (the one for Cloudflare, and how to run either), `contracts`
(what several programs have to do alike), `specs` and `site`. What a program has written is not
edited: `make generate` writes all of it again.

## What proves what

| Kind | Where | What it can find |
| --- | --- | --- |
| Tests of one module | `cortex/tests/unit`, and beside each extension | that it does not do what it says |
| Stories | `cortex/tests/link`, `cortex/tests/unit/test_story_of_a_suggestion.py` | that something a person would describe goes another way |
| A played Mac | `cortex/tests/support`, `cortex/tests/integration/test_a_week.py` | what goes wrong between the owners. The daemon is real; the clock, the hands and the camera are played. |
| A Mac that has much to do | `pytest --busy 25`, for any of these | something said during a wait that is written over by what comes back from it, and an answer that is older than the news before it |
| Simulation | `cortex/tests/simulation`, `packages/countermand/tests` | orders of events that nobody has thought of: crashes, lost and doubled messages, closed lids, wrong clocks |
| Planted mistakes | the same places | a simulation that is blind. Forty-five errors are put into the link and others into the undo, one at a time, and each has to be noticed. |
| Killed processes | `cortex/tests/process`, `packages/countermand/tests/test_ledger_killed.py` | what only a real process, a real disk and a real end can show, at moments that nobody has chosen |
| The whole program | `cortex/tests/whole` | that it does not begin, does not end, or does not begin again: after a kill, beside another one, with a part that fails or hangs, after an update |
| Everybody at once | `cortex/tests/together`, with `make together` | surfaces that say different things: the app, the extension in Chromium and the one of the editor go through whole days together, and after each step all of them are read. In one of the tests somebody presses whatever there is. |
| A real browser | `cortex/apps/browser_extension/tests/browser` | what Chromium does otherwise than its documentation says |
| Vectors | `contracts/` | that Python and TypeScript do not do the same |
| Models | [`specs/`](../specs/README.md) | a hole in the idea itself: every order of events is tried |
| Every state drawn | `contracts/views.json`, and the galleries of the desktop and the extensions | words that do not fit, by day, by night and in Chinese |

These tests can show mistakes, not that there are none. What nobody has tried is in
[What Cortex cannot do](limitations.md).
