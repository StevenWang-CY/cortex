# ADR 0014: Claude may be asked without asking you, if you say so

- Status: Accepted
- Date: 2026-12-24
- Amends: [ADR 0004](0004-privacy-context-broker.md). That whatever leaves the Mac is
  chosen, cut down and cleaned stands. There is less to choose from, and reading each
  request first is now one of two ways. Cortex begins with it.

## Context

Claude writes a better suggestion for something a rule has noticed
([ADR 0012](0012-suggestions-come-from-what-happened.md)). Under ADR 0004 it could do
so only after somebody had read and confirmed that very request. For a card that
appears while they are working, this means to be interrupted twice, first about the
request and then about the suggestion. Nobody does that for long, so for those who had
added a key and switched Claude on, it wrote nothing.

The other extreme, a switch "Allow Claude" that covers whatever will be on the screen
from then on, is what ADR 0004 was written against. A person cannot agree to what they
have never seen.

And they cannot agree to what they have not understood. A request could be put together
from seven kinds of things, the goal, the open tabs and the program in front among them.
Each had to be explained, ticked, cleaned and shown. But for a page that helps with an
error it takes the error, and perhaps the code around it, and not what else is open.

## Decision

1. **Claude is asked about two things: the same error, and a hard problem.** There it may
   know a page that no rule knows. Whoever has gone round in circles needs the way back,
   and that Cortex knows itself. Nothing about those cards ever goes.
2. **Two kinds of things can go.** What Cortex noticed always does: the error or the
   problem, and the step that the rule would take. The code in sight goes if somebody has
   switched that on. The goal, the tabs, their titles and the program in front never do.
3. **Two ways, chosen in Settings once there is a key.** *Show me each request*: the
   card comes with the step of the rule, and beside it "Ask Claude", which shows the
   request, word for word, before it goes. *Go ahead*: Claude is asked while the card is
   being prepared, and the card comes with what it wrote.
4. **"Go ahead" is said to an example.** The error in it is made up, and the code is what
   is in sight at that moment. Beside it stands which model gets such requests, at whom,
   and for how many days they are kept there. The permission consists of exactly this:
   with the code or without it, the revision of the list of what may go, who receives it,
   and the number of days. If it would have to cover more, it is over. Cortex goes back to
   showing each request, and says so where it was given.
5. **More careful than somebody who looks.** Nothing goes without being read if
   something in it looked like a secret and had to be taken out, while others can see the
   screen, or while Cortex is paused. And if the last answer was one that stays the same,
   such as that nobody takes the key, nothing more goes just to be turned away.
6. **One request for one suggestion**, within the limit in dollars, and only after the
   gate has let the suggestion through. Claude is told what the rule would do, and may
   say that it knows nothing better. If it does, or if the answer takes longer than eight
   seconds, or cannot be used, the card comes with the step of the rule. By then Cortex has
   looked once more whether there is still something to say.
7. **What went is kept, on this Mac, for a week**: when, about what, to whom, every word,
   what it cost, what came back and what became of that. One press erases it. Taking the
   permission back does not, because whoever does that may want to read what went.
8. **It is taken back with one press.** A request that has not left does not leave. One
   that is on its way is broken off, and its answer is thrown away. Forgetting what went,
   and erasing everything, break it off first as well.
9. The permission belongs to one Mac, like the key. The other Macs do not learn of it.

## Consequences

- With "Go ahead", there is one press between something that happened and help with it.
- Somebody else's words, such as a comment in the code, go to Claude without having been
  read by the person. Claude's answer can still do nothing but fill in the one step on
  the card, a page of a site that Cortex knows or a search, and that needs their press.
- The list of what went shows what ADR 0004 showed before, afterwards. That is less, and
  the page says so.
- Cleaning cannot find every secret. Whoever works with things that must not leave the
  Mac leaves the choice where it is, or leaves Claude off.
- Claude knows less than it could. `cortex/services/eval/helpfulness.py` keeps for each
  suggestion who wrote it and what became of it, so it can show whether that was enough.
