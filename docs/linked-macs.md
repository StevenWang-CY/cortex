# Linked Macs

How several Macs of one person agree, what can go wrong, and what holds anyway.
The decision and its alternatives are in
[ADR 0009](adr/0009-linked-macs.md).

## What it is for

Pause once, and every Mac is quiet. Walk to the other desk, and the page and the
line you were on are there. The day is one line, wherever you spent it. And only
the Mac you are at ever says anything.

## The parts

```
 MacBook                                relay                          Mac Studio
┌──────────────┐   sealed entries  ┌──────────────┐  sealed entries  ┌──────────────┐
│ daemon       │──────────────────>│ logs         │─────────────────>│ daemon       │
│  LinkService │   floor? shares?  │ floor, token │                  │  LinkService │
│   └ Node     │<──────────────────│ shares       │<─────────────────│   └ Node     │
└──────────────┘                   └──────────────┘                  └──────────────┘
   keys, contents                  sizes, times, counts                 keys, contents
```

`cortex/link/` is a pure core with two shells. The core decides everything and
does nothing: no clock, no socket, no disk. The daemon's shell keeps first, then
sends. The relay is the same kind of machine, run by `python -m cortex.link.server`
or, translated, by a Cloudflare Durable Object.

| Module | What it decides |
| --- | --- |
| `stamps` | what came after what, although no two clocks agree |
| `shared` | what the Macs agree on, as state that merges in any order |
| `envelope`, `chain` | who wrote an entry, that nobody changed it, and that none is missing |
| `roster` | who belongs, as a chain of statements signed by those who belong |
| `relay` | who has the floor, and shares that never add up to more than the whole |
| `meeting` | how a new Mac is let in |
| `floor` | whether this Mac may speak now, without asking anybody |
| `purse` | how much of a limit this Mac may still use, even out of touch |
| `books` | what to do when this Mac and the relay do not have the same entries |
| `membership` | what this Mac wants said about who belongs, and when to say it again |
| `node` | all of the above for one Mac |

## What we assume

The fault model. The simulator does all of this to the real code, and nothing
beyond it is promised.

**Can happen at any moment**

- A process dies between any two lines, also between writing and sending.
- A lid closes, with or without notice, for a minute or a month. Timers stand
  still meanwhile; time does not.
- Connections break and take with them what was on its way.
- The relay restarts, or forgets itself between two messages.
- Clocks are up to five minutes wrong and run up to 2 % too fast or slow. A Mac
  whose clock is further off takes no part until it is right. The relay's own clock
  may be hours wrong after it was started again.
- A Mac is restored from a backup. It then remembers less than it did.
- Somebody unlinks a Mac that is offline.
- The relay is curious and careless: it reads what it can, and may delay, repeat
  or drop. If it changes or invents an entry, or shows two Macs two histories,
  they notice.

**Must not happen**

- A Mac's Keychain or a paired Mac in hostile hands. Unlinking gives the others a
  new key; what the lost Mac had read it has read.
- The wall clock of a Mac set back while it is switched off. Limits then count as
  used up, which is too strict but never too generous.
- Two relays for one link at the same time.

## What we promise

Each promise has a name in the simulator, which checks it after every step.

| Promise | How it is kept | What would break it |
| --- | --- | --- |
| **One voice at a time.** Never do two Macs both hold the right to speak. | A lease of 90 s, counted by its holder from when the request was *sent*, on a clock that counts sleep, minus 2 %. The relay counts from when it *answered*, which is later. | `time.monotonic()`, which stops with the lid; counting from the answer's arrival; accepting an answer from before stepping back |
| **The limit holds.** Interruptions in any hour and money in any day, over all Macs, stay within the limit. | The relay hands out shares that never add up to more than the whole. A Mac holds what it used and one step more, so one that vanishes takes only that step with it. Used shares count until they leave the window. | freeing a share when it is given back; raising it before the answer; speaking before writing it down |
| **No old news.** Where you left off never jumps back. | Only the holder of the current floor may write it, and shows its token. | a Mac that slept through its lease and writes on |
| **A pause nobody lifted stands.** | Lifting names the pauses it has seen. One made elsewhere at the same moment is not among them. | last writer wins; a version number per Mac |
| **Everyone agrees** once connected, and **everything arrives**. | Logs are read to the end; merging is commutative, associative and idempotent. | |
| **The floor follows the person.** | The Mac just touched asks, and the relay asks the other to step back. | a new process that ignores what the last one was given |
| **Gone means gone.** A Mac that was unlinked reads nothing new, and nothing counts that appears in its name afterwards. | The statement that removes it is signed, hands a new key to those who stay, and names the last entry of its log. | dropping its log with it: what it wrote while it belonged still counts |
| **The talking stops.** | One announcement causes at most one request from each Mac, and whoever stepped back does not ask again at once. | asking whenever nobody seems to hold it |

Two exceptions are known, both about the limits. A Mac restored from a backup
*while it is out of touch* has forgotten what it used since then, and may use the
share it held at that time once more. Connected, it notices, and counts everything
as used. And a relay restored from an old copy has forgotten the shares it gave out
since; it learns of them as each Mac asks again.

## Two of them, drawn

These are recordings, not drawings: `python -m cortex.scripts.pictures` runs
the real code and writes down what happens. Time runs across, a slanted stroke is
a letter on its way. In the upper picture of each pair a mistake was planted.

**A lid closes without a word.** A thick stroke is a Mac that believes it may
speak; the pale one is how long that lasts. Measured with a clock that stops with
the lid, which is what `time.monotonic()` does on a Mac, the permission still
looks good after waking.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="pictures/lid-mistake-dark.svg">
  <img src="pictures/lid-mistake.svg" width="760" alt="The MacBook may speak for ninety seconds and its lid closes. Mac Studio waits until they are over and then may speak. The MacBook wakes, believes that it still may, and both speak at once.">
</picture>

Measured with a clock that counts sleep, the MacBook knows that it is over, without
asking anybody.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="pictures/lid-dark.svg">
  <img src="pictures/lid.svg" width="760" alt="The same. The MacBook wakes and knows that its time is over. Only Mac Studio speaks.">
</picture>

**A pause out of touch.** A thick stroke is a Mac that is paused. If the latest word
counted, a resume would undo a pause it never knew of.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="pictures/pause-mistake-dark.svg">
  <img src="pictures/pause-mistake.svg" width="760" alt="Both Macs are paused. Mac Studio loses its network and is paused again. The MacBook resumes. When they meet, the pause on Mac Studio is gone as well.">
</picture>

Because lifting names the pauses it has seen, the other one stands.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="pictures/pause-dark.svg">
  <img src="pictures/pause.svg" width="760" alt="The same. When they meet, the pause made on Mac Studio stands and reaches the MacBook.">
</picture>

## Letting one in, letting one go

A new Mac is let in at a meeting place. One Mac shows a code of 16 letters; both
derive from it where to meet and a key that nobody else has. The person sees the
newcomer's name on the first Mac and says yes. Only then does it get the keys.

**Unlinking works while the other Mac is away**, which is when it matters. It is
remembered until the relay has it. The Mac that is out of touch does not know yet
and goes on until what it was granted runs out, so the relay gives its floor to
nobody before then and goes on counting its shares.

**A Mac that leaves by itself says goodbye** and forgets its keys. It cannot remove
itself, for it would know the key it leaves behind. The first of the others to read
the goodbye does it. The last Mac of all takes the link with it: the relay deletes
everything it has.

## What the relay sees

Which addresses connect and when; how many Macs there are; the size of each
entry, padded; when the floor changes hands; bare numbers for the shares, filed
under names it cannot read. It sees no goal, page, file, name, reason or key.

## What never travels

Pictures, pulse, breathing, blinking, typing rhythm, inferred states,
calibration, passwords and keys, code, page text, absolute paths, and permission
to change anything. A click on one Mac never changes something on another: the
other Mac shows what is offered, and only a press there does it.

## When things go wrong

| What happens | What you notice |
| --- | --- |
| The relay is down | "Cortex can't reach the other." The day goes on. No suggestions, unless you chose otherwise. Changes wait and arrive later. |
| The relay lost everything | Link the Macs again. Each of them has the whole history. |
| The relay was restored from an old copy | It learns the latest token from the first Mac that connects, and nobody gets the floor until any forgotten lease is over. |
| A Mac was away for more than a month | It starts again from a summary the others wrote, and adds what it did meanwhile. |
| A Mac was lost or sold | Unlink it on any other. It gets nothing new. What it had read it has read. |
| A Mac was copied by Migration Assistant | It notices that it is a copy and asks to be linked under its own name. |
| A clock is wrong | That Mac says so, and takes no part until it is right. Nothing it wrote under a wrong date reaches the others. |

## How this is tested

- **Simulation.** `Node` and `Relay` run unchanged through random hours: lids,
  trains, crashes, wrong clocks, backups, somebody hopping between two desks, Macs
  that come and Macs that go. A
  run is a tape of choices, so it can be played again and shortened.
  `cortex/tests/simulation`.
- **Planted mistakes.** Fifteen errors a careful person could make are put back into
  the code, one at a time. Each has to be noticed. A simulation that finds nothing
  when something is wrong says nothing when it finds nothing.
- **Scenes.** The situations a person would describe, told step by step.
  `cortex/tests/link`.
- **Hostile letters.** After every one of 1,500 spoiled messages the relay's memory
  must equal its records.
- **Two languages, one behaviour.** Recorded sessions with every answer to the
  byte. `contracts/link`.

```
python -m cortex.tests.simulation.tell yes to two            # plant a mistake, hear the story
pytest cortex/tests/link cortex/tests/simulation             # what every pull request runs
CORTEX_SIMULATION_SECONDS=600 pytest cortex/tests/simulation # new ground
```

The first of these takes a second and prints:

```
The mistake: the relay says yes to two at once.

        mac1                    mac2                    relay
 0:33.0                         person here
                                floor >
                                                        > floor
                                                        floor >
                                > floor
        person here
        floor >
                                                        > floor
                                                        floor >
        > floor

one voice at a time: ['mac1', 'mac2'] all hold the floor at 33000
```

These tests can show errors, not their absence. What has not been tried is in
[limitations](limitations.md).
