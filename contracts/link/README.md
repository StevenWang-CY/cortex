# Sessions both relays answer to the byte

The relay exists twice: `cortex/link/relay.py` is the reference, and
`relay/cloudflare` has the same logic in TypeScript. `relay.json` holds what was
said to the reference in many situations, and what it answered. The other one has
to give the same answers.

| Who plays them | Where |
| --- | --- |
| the reference, built again from its records before every step | `cortex/tests/link/test_relay_vectors.py` |
| the reference, with its records in SQLite | `cortex/tests/link/test_relay_server.py` |
| the Worker: in memory, built again before every step, and in a Durable Object that is thrown out of memory all the time | `relay/cloudflare/test/contract.test.ts` |
| the Worker with one mistake in it, twenty-one times, each of which has to be noticed | `relay/cloudflare/test/bugs.test.ts` |

The file is written by `python -m cortex.scripts.generate_relay_vectors`. With
`--check` it only compares. The sessions of real Macs in it stay as they were
recorded, and only the answers are new; `--new-lives` records them again.

## The file

| Field | Meaning |
| --- | --- |
| `limits` | Numbers that both have to share, by module. |
| `door` | What a relay says at `/`, and how many visits one address has in a minute. |
| `wire` | Texts, and whether each of them is a letter. |
| `meeting` | The steps of one first meeting, and what the relay does about each. |
| `relay` | Stories. |

Each step is one line, so that a review shows what a change of the relay does to its
answers. A long text that repeats itself is shortened: `{"~": ["ab", ["x", 1000], "c"]}`
stands for `ab`, a thousand times `x`, and `c`.

## A story

It has a `name`, the records it begins with (`stored`), and how long a Mac may be
away before nobody waits for it (`absent_ms`). It begins with a relay that has just
been started.

| Step | What happens |
| --- | --- |
| `connect` | A connection named `line` is made. The Mac dialled `audience`, and is asked to sign `nonce`. |
| `say` | A `letter` arrives on this `line` at the time `now`. |
| `hang up` | The connection ends. |
| `restart` | The relay's process ends, all connections with it, and another one begins. |

What follows from a step:

| Field | Meaning |
| --- | --- |
| `gives` | The exact outcome: what to `keep`, what to `send` to which line, which `pages` of the logs, and which lines to `close`. What is empty is left out. |
| `records` | A fingerprint of all records after it: the first 16 digits of the SHA-256 of their canonical JSON. |
| `letters` | The same for each page as it is sent, or `null` if there is nothing to send. |

Between any two steps the relay may be thrown away and built again from its records
and from what it said about its connections. That must not change a single answer.
