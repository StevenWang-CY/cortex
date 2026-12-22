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
   is written down as void, and the late original is refused. Nothing is forgotten
   while its permission could still be presented.
2. **Only the participant's own memory says how to undo.** What a command claims
   about the former state is ignored, and no longer travels.
3. **An accepted change stays.** For five minutes it can be undone with one press.
   After that the transaction is closed as kept.
4. **What a person has used since is theirs.** An undo leaves it alone and says so.
5. **Changes need one press for exactly what is shown** (`authorized`), and that is
   the default. There is no mode in which Cortex changes anything by itself.
6. The rules are a library without Cortex in it,
   [countermand](../../packages/countermand/README.md), in Python and TypeScript,
   held together by shared vectors.

## Consequences

- "Undone" on the screen means that every change is gone, or names the one that is
  not.
- The journal of a browser that was reinstalled is empty. An undo then finds
  nothing and says so.
- Every participant needs storage that survives its process. A power cut may still
  take the last write of the browser's own store; the daemon's is synchronised.
