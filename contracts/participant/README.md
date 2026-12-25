# Stories for participants

A participant is whoever changes something because Cortex asks for it: a browser
profile or an editor window. `browser.json` and `editor.json` hold the messages a
daemon would send to it, and short stories told with those messages. Every
participant has to end each story the way it is written here.

| Who plays them | Where |
| --- | --- |
| the Python reference | `cortex/tests/unit/test_participant_vectors.py` |
| the TypeScript participant, with a screen made of memory | `packages/countermand/ts/test/vectors.test.ts` |
| each extension, with its real effects and its real store | its own tests, with `packages/countermand/ts/test/vector-runner.ts` |

The files are written by `python -m cortex.scripts.generate_participant_vectors`, from
the daemon's own schema and the stories in `cortex/scripts/participant_stories.py`. With
`--check` it only compares.

`times.json` says how long two things count, in milliseconds. Both numbers are written in
`packages/countermand`, and nobody has one of their own:

- `word_holds_ms`: so long after a person has asked for an undo, it takes back even what
  they are using. Later they may think otherwise, so it is an undo like any other, and what
  is in use stays.
- `let_go_after_ms`: so long after its permission has ended a participant knows how to undo
  a change, unless it hears that the change is kept. Asked later, it says that it has left
  the change as it is, and it goes on saying so for as long again. After that it knows
  nothing of the change any more.

## A file

| Field | Meaning |
| --- | --- |
| `surface`, `instance` | What kind of participant is meant, and the name under which it has to answer. |
| `workspace` | Every file in the stories lies in this folder. `movedTo` in the runner moves them to a real one. |
| `wall` | What the wall clock says when a story begins, in milliseconds. |
| `coordinators` | The daemons that speak, `A` and `B`: the `boot_id` of each. |
| `frames` | The messages, by name. |
| `everything` | A manifest with one step of every kind the daemon can ask for. A participant checks the whole list before it does its own part, so it has to know them all. |
| `texts` | What an effect may say about its trouble (`said`), and what of it stands in the receipt (`written`). The daemon takes 500 characters and none that is cut in half, and a receipt that it cannot read is never confirmed. If the effect says nothing, the code of the trouble stands there. In all of these it is `busy`. |
| `searches` | Words, and whether they can be searched for (`good`). A search leaves this Mac. So it is one line of at most 200 letters, with more in it than spaces of any kind, and it is checked where it is made and again where it is carried out. |
| `stories` | Each with a `name`, a reason why it matters (`why`) and its `moves`. |

A story begins with a participant that remembers nothing and has just met `A`.

Every command carries two clocks of the daemon that sends it. The one in `..._mono_ns`
never goes back, and counts for one `boot_id`. By that one a participant tells what is
new from what is long over, because the other can be wrong, or set. The rule is in
[`journal.py`](../../packages/countermand/src/countermand/journal.py).

## Moves

| Move | What happens |
| --- | --- |
| `deliver: frame` | This message arrives. |
| `die: {before or after: point}` | The process ends at this point of whatever comes next. Points are the write before the change (`begin`), the change itself (`make`), the write of its outcome (`finish`), taking it back (`undo`) and the write of that (`close`). |
| `restart: coordinator` | The process starts again from what survived, and meets this coordinator. |
| `connect: coordinator` | This coordinator says hello, for the first time or again. |
| `wait: ms` | The wall clock moves. A negative number sets it back. |
| `allow: yes or no` | This participant may change something, or may only suggest. |
| `consent: revision` | Permissions given under an older consent no longer count. |
| `obstacles: n` | The next `n` attempts to undo something fail. |
| `damage: true` | What is stored can no longer be read. |
| `person: deed` | The person `reads it`, `makes it their own` or `closes it`. |
| `confirm: which` | The daemon confirms the `latest` report, an `earlier` one, or `somebody else's`. |
| `expect: {...}` | Look around. |

An `expect` names what was said since the last look (`says`), how many changes a
person would find now (`standing`), how many were ever made (`made`), and where it
matters the phase of a step in the `journal`, the number of `entries` in it, and
whether everything that is the person's own is `untouched`.

Each line in `says` gives some fields of a receipt, with `inverse` for its decoded
`inverse_payload_json`. `{"again": true}` is a receipt that was sent before, letter for
letter.

Two rules hold in every story and are not written out. Receipts with the same
`idempotency_key` have the same content. And no receipt says how to undo a change:
its inverse is empty, or says that nothing is there, or that something may be.
