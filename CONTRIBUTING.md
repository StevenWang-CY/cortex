# Working on Cortex

Cortex is for macOS and stays there. How it works inside, and where things are, is in
[Architecture](docs/architecture.md). What its programs say to each other, and how to add a
message, is in [Interfaces](docs/interfaces.md).

## Setting up

You need macOS 14 or later, and exactly these versions, because the scripts that build the app
take no others:

| | | It is pinned in |
| --- | --- | --- |
| uv | 0.10.12 | `cortex/pyproject.toml` |
| Node.js | 22.23.2 | `.node-version` |
| pnpm | 9.15.9 | `cortex/apps/browser_extension/package.json` |

uv fetches the right Python by itself. On a Mac with Intel you need [Rust](https://rustup.rs) as
well, and some minutes more: `cryptography` has no package for these Macs any more, so
`make setup` builds it there.

```sh
git clone https://github.com/StevenWang-CY/cortex.git
cd cortex
make setup        # what the app and both extensions are made of
make precommit    # two checks before every commit
make app
```

A Cortex that runs from source keeps its days in `storage/`, apart from one that is installed.
But the two want the same ports, so quit the installed one before you start it.

To connect a browser or an editor to a checkout, build the extensions once: `make ext vsix`.
Settings, *Browser and editor*, takes them from there.

What should differ from the defaults goes into a file `.env` in the folder in which you start
Cortex. [`cortex/.env.example`](cortex/.env.example) names all of it. A key for Claude can
come from your shell, as `ANTHROPIC_API_KEY` or `AWS_BEARER_TOKEN_BEDROCK`, but one that was
pasted into the app goes first. Until you switch Claude on, nobody is asked.

## The commands

| | |
| --- | --- |
| `make app` | The app, with the daemon in it. |
| `make dev` | The daemon alone, in the terminal. |
| `make test` | The tests in Python, on all cores. `make test JOBS=2` leaves some of the Mac to you. |
| `make together` | The app, a real browser and an editor, all connected, through whole days. It builds what it needs and takes about three minutes. |
| `make lint`, `make typecheck` | ruff, and mypy at its strictest. |
| `make generate` | Writes again whatever a program has written. |
| `make contracts` | Links, settings, messages and versions that have to agree. |
| `make ext-dev` | Builds the extension for the browser again after every change. |
| `make specs` | Checks the [two models](specs/README.md), of undo and of the right to speak. It needs Java 8 or later. |
| `make dmg` | An image for your own Mac. How others get one is in [the guide to releases](docs/release.md). |
| **`make ci`** | Lint, types, tests, generated files and contracts. Before every pull request. |
| **`make verify`** | That, and coverage, the package, both extensions, the relay and known holes in libraries. After a change to an extension, to `packages/` or to `relay/`. |

One file alone: `uv run --project cortex --locked --extra dev pytest cortex/tests/link/test_meeting_and_wire.py`

## What keeps it whole

- **One owner for each piece of state.** The pause, the goals, the day, the limits and the
  settings are each kept by one object, and everybody else asks it.
  [`parts.py`](cortex/services/parts.py) puts them together.
- **A document is composed once and drawn many times.** The card, the popup and the panel in
  the editor get the same document, with every word in it, from
  [`presentation`](cortex/services/presentation). What draws it works out no state, no
  deadline and no sentence.
- **What a program has written, nobody edits.** Change what it follows from, run
  `make generate`, and commit both.
  [`generated.py`](cortex/scripts/generated.py) knows what follows from what.
- **Every promise has a test that fails without it.** Take your change out and watch the test
  fail. For linked Macs and for undo a simulation does that every time: it is given
  [mistakes](cortex/tests/simulation/mistakes.py) and has to notice each. Add yours.
- **What was found by luck becomes a scene.** When a random run finds something, tell it step
  by step in `cortex/tests/link` or in the stories of
  [countermand](packages/countermand/README.md), so that the next time needs no luck.
- **A test touches nothing of yours.** It has a home of its own, and opens no window on your
  screen, no camera, no Keychain and none of the browsers you have installed.

What macOS, Chrome and Qt do that nobody expects is in [AGENTS.md](AGENTS.md), each with the
place that keeps us out of it.

## How it is written

Plain, exact and short, in the code as on the screen. What Cortex says to people follows
[Words](docs/design.md#words). A comment gives the rule that the code follows now, and the
reason; what it was like before is in the history. What is no longer used goes, together
with its tests.

## Pull requests

One thing at a time. The subject says what is different for whom, such as `fix(undo): an undo
may arrive before its change`. The description says why, how you know that it works, and what
you have not tried. If somebody can see the change, show it by day and by night.

Sign off every commit with `git commit -s`. By that you say that you may give it away under
the [MIT licence](LICENSE), as the
[Developer Certificate of Origin](https://developercertificate.org) puts it.

What has no place here: other systems than macOS, a change to somebody's screen that cannot
be taken back, anything that leaves the Mac without its owner having switched that on, and
any guess at how a person feels from their hands or their face.

A bug, a question or an idea: [Support](SUPPORT.md). A hole that somebody could use:
[Security](SECURITY.md), and not a public issue.
