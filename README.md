<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/pictures/day-dark.svg">
  <img src="docs/pictures/day.svg" alt="A working day drawn as one line, from a MacBook to a Mac Studio and back.">
</picture>

# Cortex

**Cortex keeps your place.** A Mac app that draws your day as one line, across
every Mac you work on. When you go round in circles it says so once, offers what
it can do about it, and undoes it if you ask.

[Install](#install) ·
[Documentation](docs/README.md) ·
[What it cannot do](docs/limitations.md) ·
[Changelog](CHANGELOG.md)

Alpha, for macOS 13 and later, on Apple silicon and Intel. MIT.
[![ci](https://github.com/StevenWang-CY/cortex/actions/workflows/ci.yml/badge.svg)](https://github.com/StevenWang-CY/cortex/actions/workflows/ci.yml)

## What it does

**The day is one line.** One ruled line for each Mac, one stroke for wherever you
are. Where you stop, it stops. Where you were with one thing for long it is heavier,
and what was hard going is underlined, with the reason: *the same error*. There is no
score and no streak.

**One suggestion, one press.** You have worked beside the same error for eight
minutes: Cortex offers to open the page that explains it, when you save, when a run ends
or when your hands rest, and not in the middle of a line. Nothing happens before you
press. Afterwards you can take it back for five minutes, and what you have used since
stays yours.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/pictures/app-dark.png">
  <img src="docs/pictures/app.png" width="880" alt="The window: the goal in large letters, the day as a line that leans from one Mac to another and back, and three things to pick up. Beside it a card, The same error for eight minutes, with a page to open, and the same card afterwards: Done, one tab opened, Undo until 15:32.">
</picture>

**The other desk.** Sit down at another of your Macs, and the page and the line
you were on are offered there, if you have allowed that.

**Pause means pause.** On every Mac at once: no suggestions, and no sensing.

It works with Chrome, Edge and VS Code. It plans by itself on your Mac. If you add
your own key, it can ask Claude about an error or a hard problem: you read each request
before it goes, or you agree to an example once and read them afterwards.

It needs none of the permissions macOS asks about, neither for your keys nor for your
screen.

## What it does not do

- It changes nothing without a press for exactly what is shown.
- It never tells you that you are stressed. How long you stayed with one thing can be
  told from what was in front of you. How strained you are cannot be read from hands,
  pulse or face, so Cortex does not pretend to:
  [what was measured](docs/model-cards/focus-and-strain.md).
- The camera is closed until you want something of it: your own breath while you
  breathe for five minutes, a look at what can be read of you, or, if you switch that
  on, an open camera while you work. Then Cortex knows reading from an empty chair and
  draws your pulse through the day. No picture is kept, nothing leaves your Mac, and it
  never says how you feel.
- It sends nothing anywhere unless you link another Mac or add a key.
  [What leaves, and what never does](docs/privacy.md).

## How several Macs agree, and what happens when they can't

Several Macs are a distributed system, and one of them is usually asleep. A pause
must not be lost. A limit has to hold on a train. And only the Mac you are at may
speak. A small relay that you run yourself settles the order and can read nothing.

A lid closes without a word while its Mac may speak. Measured with the clock most
programs use, that permission still looks good after waking:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/pictures/lid-mistake-dark.svg">
  <img src="docs/pictures/lid-mistake.svg" width="760" alt="The MacBook may speak for ninety seconds and its lid closes. Mac Studio waits until they are over and then may speak. The MacBook wakes, believes that it still may, and both speak at once.">
</picture>

The picture is a recording: the real code, with one mistake planted in it. Forty-five
such mistakes are put back one at a time, and the simulator has to notice each.

```
python -m cortex.tests.simulation.tell asleep
```

**[Linked Macs](docs/linked-macs.md)** has the assumptions, the promises, what
breaks each of them, and what has not been tried.

## An undo that may arrive first

You press Undo. The undo overtakes the change, finds nothing to undo, and says
*done*. Then the change arrives. The part of Cortex that knows better is a library
without Cortex in it, for Python and TypeScript:
**[countermand](packages/countermand/README.md)**.

## Install

Take the disk image for your Mac from the
[releases](https://github.com/StevenWang-CY/cortex/releases/latest): `arm64` for Apple
silicon, `x86_64` for Intel. Both are signed, and Apple has checked them. Open it, drag Cortex into
Applications, and open it there. The first start has five stops, and you can pass each of
them: what it does, focus and strain, the browser and the editor, Claude, another Mac.
**[Setup](docs/setup.md)** goes through all of it, and says what to do when something does
not work.

Or build the image yourself, with Xcode's command line tools,
[uv](https://docs.astral.sh/uv/), Node 22 and [pnpm](https://pnpm.io/). It is in `dist/` then:

```
git clone https://github.com/StevenWang-CY/cortex.git
cd cortex
make setup dmg
```

## Work on it

```
make app       # the app from source, with the daemon in it
make test      # the Python tests
make verify    # everything a release is checked with
```

[CONTRIBUTING.md](CONTRIBUTING.md) has the rest: the pinned versions, the rules that
keep this whole, and what a change needs.

## Where things are

| | |
| --- | --- |
| [`cortex/link`](cortex/link) | how Macs agree: a pure core, its daemon service, its relay |
| [`packages/countermand`](packages/countermand) | changes that can be taken back, and the laboratory that tests both |
| [`relay`](relay) | running a relay: a Mac mini, a small server, a Cloudflare Worker |
| [`cortex/services`](cortex/services) | the daemon |
| [`cortex/apps`](cortex/apps) | desktop, browser, VS Code, and what they share |
| [`contracts`](contracts) | every state every surface must draw, and recorded sessions two languages must repeat |
| [`docs/design.md`](docs/design.md) | how it looks, speaks and moves |
| [`docs/adr`](docs/adr) | decisions, with what was turned down |
| [`site`](site) | the website |
