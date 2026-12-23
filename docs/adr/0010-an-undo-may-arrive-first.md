# ADR 0010: An undo may arrive first, and an accepted change stays

- Status: Accepted
- Date: 2026-12-22
- Supersedes: the default `suggest_only` in
  [ADR 0001](0001-conservative-support-inference.md) and
  [ADR 0003](0003-transactional-authority-and-sqlite.md). Exact, one-time
  authority for exactly what was shown stands unchanged.

## Context

A change to somebody's browser or editor is made by a participant: an extension
that can be killed at any line and hears commands late, twice or out of order.
Running the real coordinator against the real extensions in a simulator showed
what the previous protocol did not survive:

- An undo that came before its change was answered "nothing to undo" and
  forgotten. The change arrived next and was made. The daemon said undone; the
  tab stood open.
- A participant forgot a change as soon as its undo was confirmed. The same
  command, repeated, was carried out again.
- An undo pressed while the receipt of the change was still on its way failed
  for ever. With an undo at a random moment and no fault at all, 91 of 200 runs
  ended wrong.
- Changes a person had accepted were taken back after five minutes, when focus
  returned, or at the next start of Cortex, whether or not they were in use.

## Decision

1. **A participant remembers.** Its journal is written before it acts and is one
   write with the report of what happened. An undo for something it has never seen
   is written down as void, and the late original is refused. It lets go of a change
   when the desk says that it stays, or after thirty days, which is longer than the
   desk ever asks. Asked later, it says that it left the change, and not that there
   was nothing.
2. **Only the participant's own memory says how to undo.** What a command claims
   about the former state is ignored, and no longer travels.
3. **A suggestion is agreed to once, as a whole**, with one press for exactly what is
   shown (`authorized`). If one of its steps cannot be done, the others are taken
   back. Whoever wants something again gets a new suggestion. This is the default, and
   there is no mode in which Cortex changes anything by itself.
4. **An accepted change stays.** For five minutes it can be undone with one press.
   After that the transaction is closed as kept. Only three things take it back: the
   person, a step that failed beside it, and a withdrawn permission while the five
   minutes last.
5. **What a person has used since is theirs.** An undo leaves it alone and says so.
   If the person presses Undo themselves, it goes although it is in use; that word
   holds for ten minutes, in case it has to wait for a browser that is closed.
6. **An undo is said again until somebody has answered**, less and less often, for
   two weeks at most. If the answer is that it did not work, the card says so and waits
   for the person.
7. The rules are a library without Cortex in it,
   [countermand](../../packages/countermand/README.md), in Python and TypeScript,
   held together by shared vectors.

## Consequences

- "Undone" on the screen means that every change is gone, or names the one that is
  not.
- The journal of a browser that was reinstalled is empty. An undo then finds
  nothing and says so.
- Every participant needs storage that survives its process. A power cut may still
  take the last seconds of the browser's own store, which Chrome writes without
  waiting for the drive; the daemon waits. An undo can then say that there was nothing
  to take back, although the browser has opened the tab again with its session.
- Whoever is told something may act on it for good. So nothing is told to anybody
  before it is safely written.
- One approval keeps the states few. With several approvals in one transaction, most
  of the mistakes that a second reader found were about what one of them does to the
  other.
- The rules are small enough to be checked in every order:
  [`specs/Undo.tla`](../../specs/Undo.tla), and recorded runs of the code against it.
