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

`cortex/link/` has a pure core and, around it, five modules that reach the world. The core
decides everything and does nothing: no clock, no socket, no disk. The relay is the same kind of
machine, run by `python -m cortex.link.server` or, translated, by a Cloudflare Durable Object.
How to run either is in [the relay's own guide](../relay/README.md).

| Module | What it decides |
| --- | --- |
| `stamps` | what came after what, although no two clocks agree; and what time of day it is, by two of them |
| `shared` | what the Macs agree on, as state that merges in any order |
| `envelope`, `chain` | who wrote an entry, that nobody changed it, and that none is missing |
| `roster` | who belongs, as a chain of statements signed by those who belong |
| `relay` | who has the floor, and shares that never add up to more than the whole |
| `meeting` | how a new Mac is let in |
| `floor` | whether this Mac may speak now, without asking anybody |
| `purse` | how much of a limit this Mac may still use, even out of touch |
| `books` | when a change becomes an entry, and what to do when this Mac and the relay do not have the same ones |
| `membership` | what this Mac wants said about who belongs, and when to say it again |
| `node` | all of the above for one Mac |

| Module | What it reaches |
| --- | --- |
| `vault` | the Keychain: the keys of this Mac, and whether all that lies here is its own |
| `connection` | the way to the relay |
| `driver` | clock and disk. It runs the node: keeps, then sends, then tells. |
| `account` | the disk: both limits, for as long as there is no node that keeps them |
| `service` | the rest of Cortex, which talks to nobody else here, also on a Mac that is not linked |
| `server` | the network, as the relay |

## What we assume

The fault model. The simulator does all of this to the real code, and nothing
beyond it is promised.

**Can happen at any moment**

- A process dies between any two lines, also between writing and sending.
- A lid closes, with or without notice, for a minute or a month. Timers stand
  still meanwhile; time does not.
- Connections break and take with them what was on its way.
- The relay restarts, or forgets itself between two messages.
- Any clock is wrong, the relay's too, by minutes or by a year, and is set right
  again. The clock that counts sleep runs up to 2 % too fast or slow.
- A Mac is restored from a backup. It then remembers less than it did.
- Somebody unlinks a Mac that is offline.
- One Mac runs a newer Cortex than the other.
- The relay is curious and careless: it reads what it can, and may delay, repeat
  or drop. If it changes or invents an entry, shows two Macs two histories, or
  keeps something from one that another has mentioned, they notice.

**Must not happen**

- A Mac's Keychain or a paired Mac in hostile hands. Unlinking gives the others a
  new key; what the lost Mac had read it has read.
- The wall clock of a Mac set while it is switched off, for as long as nobody can
  tell. Set back, limits count as used up, which is too strict. Set forward, they
  count as free until the clock is put right or the relay is reached. From then on
  they count as used.
- Two relays for one link at the same time.
- Letters on one connection overtaking each other. A WebSocket does not do that, and
  the right to speak relies on it.
- The relay's clock jumping ahead while the relay is running. Our server reads the
  clock on the wall once and counts by itself from there. A Cloudflare Worker cannot,
  so there we rely on Cloudflare's clocks.

Between "may I speak" and the card on the screen a few milliseconds pass. A lid that
closes right there can show the card after waking, so the question is asked again
when it is shown.

## What we promise

Each promise has a name in the simulator, which checks it after every step.

| Promise | How it is kept | What would break it |
| --- | --- | --- |
| **One voice at a time.** Never do two Macs both hold the right to speak. | A lease of 90 s, counted by its holder from when the request was *sent*, on a clock that counts sleep, minus 2 %. The relay counts from when it *answered*, which is later. | `time.monotonic()`, which stops with the lid; counting from the answer's arrival; accepting an answer from before stepping back |
| **The limit holds.** Interruptions in any hour and money in any day, over all Macs, stay within the limit. | The relay hands out shares that never add up to more than the whole. A Mac holds what it used and one step more, so one that vanishes takes only that step with it. What was used counts until the hour, or the day, is over by any clock: both are counted 2 % longer. | freeing a share when it is given back; raising it before the answer; speaking before writing it down; an hour that is over when a fast clock says so |
| **No old news.** Where you left off never jumps back. | Only the holder of the current floor may write it, and shows its token. | a Mac that slept through its lease and writes on |
| **A pause nobody lifted stands**, and one that was lifted stays lifted. | Lifting names the pauses it has seen. One made elsewhere at the same moment is not among them. | last writer wins; a version number per Mac; a summary by somebody who has not heard of the resume |
| **A withdrawal counts everywhere.** | It has a name. A permission knows which withdrawals came before it, and is void if there is another. | comparing times, when one of the clocks is slow |
| **Forgotten is forgotten.** | What the person wants forgotten, a day or everything, is erased as soon as a Mac hears of it, from its disk too, and is not taken in again, [however late somebody tells it](#forgetting-a-day). A summary follows at once, so that the relay and every Mac can drop the sealed entries that held it. If the Mac whose turn it is cannot write one, the next in line does. The relay waits for a Mac that is away, for a month at most. | hiding it, because the note that hides it is dropped one day; naming what is to go, because a Mac that is away has something nobody knows of |
| **Everyone agrees** once connected, and **everything arrives**. | Logs are read to the end; merging is commutative, associative and idempotent. | |
| **The floor follows the person**, and where they left off goes with it, also while nobody is to be spoken to. | The Mac just touched asks, and the relay asks the other to step back. What an open camera sees is worth a touch of half a minute ago, because it also sees whoever types at the Mac beside it. Only in a pause, when nothing is measured, does no Mac have the floor. | a new process that ignores what the last one was given; taking "not now" for "not here" |
| **Gone means gone.** A Mac that was unlinked reads nothing new, and nothing counts that appears in its name afterwards. | The statement that removes it is signed, hands a new key to those who stay, and names the last entry of its log. | dropping its log with it: what it wrote while it belonged still counts |
| **The talking stops.** | One announcement causes at most one request from each Mac, and whoever stepped back does not ask again at once. | asking whenever nobody seems to hold it |

Two exceptions are known, both about the limits. A Mac restored from a backup
*while it is out of touch* has forgotten what it used since then, and may use the
share it held at that time once more. Connected, it notices, and counts everything
as used. And a relay restored from an old copy has forgotten the shares it gave out
since; it learns of them as each Mac asks again.

For the time out of touch a Mac needs something in hand, and what it holds is missing for the
others. So only the Mac that somebody was at last keeps a share, or all of them if the limit is
large enough for that, and none that nobody has touched for a day.

## When a change becomes an entry

A change counts on this Mac at once. It becomes an entry in this Mac's log, for the
others to read, when three things are true. Until then it waits, and everything that
waited goes out as one entry.

**It is connected.** Nothing is written into the log for later. An hour without the
relay is one letter afterwards, and the relay does not learn how much was done.

**It has read its own log to the end.** A Mac that went back to a backup does not
remember what it wrote. If it wrote first and read later, two different entries
would claim one place, and somebody would have to give way.

**Its clock and the relay's agree.** The greeting says what time the relay thinks it
is. If that is more than five minutes from here, one of the two is wrong, and nobody
can tell which. Changes are full of dates, so they wait. What the person asks for at
once does not: a pause, a resume, a withdrawal, a goodbye. The Mac also
goes on listening, and has its floor and its shares, which are counted on a clock
that nobody can set. Once the clocks agree, whatever was written under a date that
has not come is put right before anybody sees it. That something is to be forgotten is
about dates as well, so the others hear of it then. Here it goes at once.

The same doubt decides what cannot be taken back. Old days are thrown away only when
*both* clocks say so. A pause lasts as long as somebody has asked for, whatever happens
to a clock on a wall: where it was pressed it is counted on the clock that nobody can set,
as on a Mac by itself. The others count in the same way what was left of it when they heard
of it. Since only the clocks on the walls could tell them how much that was, there both have
to say that it is over, and it never lasts longer than the whole of it from then on. A Mac
whose clock is more than five minutes out tells the hour that this one will show in the end.

## Forgetting a day

What is only ever added merges by itself. Taking something away does not, and a Tuesday that somebody
wants forgotten has to go from Macs that are switched off, and from letters that nobody has sent yet.

**It is a stretch of time, and no list.** Nobody can name all that began on that Tuesday, because the
MacBook in the drawer has an hour of it that it has told nobody. So the others hear "whatever began
between these two moments", and each Mac holds that against what it has, what it is told later, and
what it is about to tell. As each thing begins once, it makes no difference whether the thing or the
wish arrives first. In the end the same is gone everywhere, and the days beside it are whole. A stay
that went on beyond it begins where it ends.

**A goal is named more than once.** If somebody wrote "Thesis" on Monday and again on Tuesday, and only
the latest word were kept, then a Mac that has heard both would lose it with the Tuesday, and one that
hears of the Monday last would not. So each naming stands by itself. And of the goal that holds it stays
known when it was named, without a word of what it was. Otherwise an older one that comes in late would
take its place.

**A Mac comes back after two months.** The relay has long dropped the entries that it missed, so it
starts over from a summary. The wish stands in there: it is kept for half a year, as long as any Mac
keeps a day of its own. The hour from Tuesday goes from what still waits here, and from the database.
But often it has gone out already, because a Mac tells what waits as soon as it is connected, and reads
after that. So whoever starts over also looks through what it has told itself since, and if there is
something of that Tuesday in it, another summary is due. After that nobody has the sealed entry any more,
neither the relay nor the Mac that wrote it.

**Today can be forgotten up to now.** Up to when that is goes by whichever clock is ahead, and is later
than any date that a Mac has told. Whatever happens from then on is to stay, so a Mac whose clock is some
minutes behind gives it that date instead of its own. On one whose clock is ahead, what it has not told
yet may bear a later date although it was before. So the wish also says when it was made by the clock of
the relay, which is the same one for all of them, and each Mac works out what its own has shown then.

**What stays** are pauses, and how much money was spent in which hour, because a limit counts on it. Both
are numbers that do not say what somebody did.

## Two versions of Cortex

A shared part never changes its form; what is new gets a part of its own. An older
Mac keeps entries with parts it does not know, reads them after its update, and
writes no summaries until then, because the relay would drop the entries that a
summary replaces.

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
newcomer's name on the first Mac and says yes. Only then does it get the keys, sealed
once more for it alone, so that a code found later on a photograph opens nothing.

**What each of them had before.** The newcomer reads first what holds there. Then it brings what
is shared of its own: its days and sessions of the last three months, and its goals. The goal that
was named last holds on both, and of a limit the stricter one. The quiet hours are those of the Macs
that were there first, or the newcomer's if they have none. If linking has changed something that
somebody chose, the page *Your Macs* says what, and whose it is now.

A Mac writes its keys into the Keychain once, as it received them. When somebody
leaves, those who stay get a new one, which stands in the signed roster, sealed for
each of them, and can be read there again at any time.

**Unlinking works while the other Mac is away**, which is when it matters. It is
remembered until the relay has it. The Mac that is out of touch does not know yet
and goes on until what it was granted runs out, so the relay gives its floor to
nobody before then and goes on counting its shares.

**A Mac that leaves by itself says goodbye** and forgets its keys. It cannot remove
itself, for it would know the key it leaves behind. The first of the others to read
the goodbye does it. The last Mac of all takes the link with it: the relay deletes
everything it has. At Cloudflare, what was deleted can be restored for thirty days, as
sealed as it was.

## What the relay sees

Which addresses connect and when; how many Macs there are; the size of each entry,
rounded up; which Mac was used last, to the second, and when the right to speak
changes hands; and of each limit its height, its window, and when something was used of
it. The limits are filed under names it cannot read, but an hour and a small number are
easily told from a day and a large one. So it can work out when Cortex speaks, and when
money was spent. It sees no goal, page, file, name, reason or key.

## What never travels

What the camera sees, how long you stayed with one thing, what was hard going,
why Cortex spoke, passwords and keys, code, page text, absolute paths, and
permission to change anything. A click on one Mac never changes something on
another: the other Mac shows what is offered, and only a press there does it.

## When things go wrong

| What happens | What you notice |
| --- | --- |
| The relay is down | "Cortex can't reach Mac Studio." The day goes on. No suggestions, unless you chose otherwise. Changes wait and arrive later. |
| The relay lost everything | Link the Macs again. Each of them has the whole history. |
| The relay was restored from an old copy | It learns the latest token from the first Mac that connects, and nobody gets the floor until any forgotten lease is over. If a Mac was let in or unlinked since the copy, or one has written more than the 256 entries it keeps of its own, the Macs say that the relay tells a different story. Then link them again, through the same relay if you like. Each of them has the whole history. |
| A Mac was away for more than a month | It starts again from a summary the others wrote, and adds what it did meanwhile. |
| A Mac was lost or sold | Unlink it on any other. It gets nothing new. What it had read it has read. |
| A Mac was copied by Migration Assistant | It notices that it is a copy and asks to be linked under its own name. |
| A clock is wrong | The Mac says that it and the relay disagree about the time, and by how much. Pauses still reach everybody. The rest waits until the clock is right. |
| The relay keeps something back | The Mac that misses it says so, once another Mac has mentioned it. |
| One Mac has an older Cortex | It says which Mac has a newer one. Nothing is lost; it reads the rest after its update. |

## How this is tested

- **Simulation.** `Node` and `Relay` run unchanged through random hours: lids,
  trains, crashes, clocks set to next year, backups, a month in which nobody comes
  back, somebody hopping between two desks, Macs that come and Macs that go. A run is
  a tape of choices, so it can be played again and shortened.
  `cortex/tests/simulation`.
- **Planted mistakes.** Forty-five errors a careful person could make are put back
  into the code, one at a time. Each has to be noticed. A simulation that finds
  nothing when something is wrong says nothing when it finds nothing.
- **Scenes.** The situations a person would describe, told step by step.
  `cortex/tests/link`.
- **Hostile letters.** After every one of 1,500 spoiled messages the relay's memory
  must equal its records.
- **Two languages, one behaviour.** Recorded sessions with every answer to the
  byte. `contracts/link`.
- **Whole daemons.** Two of them, a browser and a relay, each a process of its own. They are killed
  at moments that chance chooses, in the middle of whatever somebody does. The relay hangs, the
  network breaks in the middle of a letter, the clock of a Mac or of the relay is set, and a disk gets
  full: `cortex/tests/process`. In one process, with clocks that are played, everything a person would
  see on two Macs: `cortex/tests/unit/test_link_sharing.py` and its neighbours.
- **A model of the right to speak.** Everything else left out, and every order of
  events tried, with seven mistakes that must be found. [`specs`](../specs/README.md).

```
python -m cortex.tests.simulation.tell yes to two            # plant a mistake, hear the story
pytest cortex/tests/link cortex/tests/simulation             # what every pull request runs
CORTEX_SIMULATION_SECONDS=600 pytest cortex/tests/simulation # new ground
CORTEX_PROCESS_SECONDS=200 CORTEX_PROCESS_SEED=7 pytest cortex/tests/process # more real kills
```

The first of these takes a second and prints a story like this one:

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
