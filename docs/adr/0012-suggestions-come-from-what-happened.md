# ADR 0012: Suggestions come from what happened

- Status: Accepted
- Date: 2026-12-22
- Narrows: [ADR 0001](0001-conservative-support-inference.md). Its estimate no
  longer starts a proposal. The claim boundary and the abstention stand.

## Context

A suggestion used to begin with an estimate: for so many seconds the way somebody
typed and moved between windows looked like a need for support. The estimate cannot
say what is wrong. Without Claude the plan was then general advice, such as "Focus
on the function you're in", or a list of tabs to close, which Cortex cannot take
back and therefore may not do. By default nothing could ever be agreed to, and all
the care about consent and undo served nobody.

The estimate has another weakness that no engineering removes: nobody has shown that
it finds the moments at which help is welcome.

## Decision

A suggestion begins with something that happened on the screen and that anybody can
check: [`cortex/services/noticing`](../../cortex/services/noticing/rules.py).

| Rule | What has happened | The one step |
| --- | --- | --- |
| Same error | An error appeared while they were working on a file and has been in sight for eight minutes of work | The page about it by those who report it, or a search |
| Hard problem | A third failed attempt at one LeetCode problem | A page about the method |
| Adrift | They named a goal, and ten minutes went to videos and social sites that have nothing to do with it | Back to the file or page they were at |
| Scattered | Eight pages in four minutes, and one that is open where they had stayed | Back to that page |

1. **No step, no suggestion.** Every rule offers one change that Cortex can make and
   take back. If there is none, it says nothing.
2. **Only what was seen.** Minutes count if somebody looked at both ends of them. An
   error that was there before is not mentioned, because they may well know it. The
   reasons on the card are the facts the rule went by.
3. **Nothing twice.** What was shown is not shown again for hours, whatever came of it.
4. **The estimate can only hold back.** While it says that somebody works steadily,
   Cortex waits. It starts nothing. What somebody says themselves can do more:
   [ADR 0013](0013-focus-and-strain.md), point 3.
5. **Claude writes, it does not decide when.** For those who switch it on, it may
   write a better plan for what a rule has noticed. A plan without a step is replaced
   by that of the rule.

## Consequences

- Cortex speaks less often, and each time there is something to press.
- Suggestions work without Claude and without the camera, and send nothing anywhere.
- The arms, thresholds and models that chose between kinds of advice are gone.
- The thresholds (eight minutes, three attempts, ten minutes, eight pages) are
  judgement, not results. The randomised study that Cortex can run for those who
  agree to it asks the right question of them: does speaking help, compared with
  staying silent?
- Errors that only a terminal shows are not noticed, because no program tells Cortex
  about them.
