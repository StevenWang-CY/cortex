# ADR 0014: Claude may be asked without asking you, if you say so

- Status: Accepted
- Date: 2026-12-24
- Amends: [ADR 0004](0004-privacy-context-broker.md). What it says about what may leave
  the Mac, and how it is cleaned, stands. Reading each request first is now one of two
  ways, and stays the one Cortex begins with.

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

## Decision

1. **Two ways, chosen in Settings once there is a key.** *Show me each request*: the
   card comes with the step of the rule, and beside it "Ask Claude", which shows the
   request, word for word, before it goes. *Go ahead*: Claude is asked while the card is
   being prepared, and the card comes with what it wrote.
2. **"Go ahead" is said to an example.** The page shows a request made from what is open
   at that moment, and the kinds of things that may go are ticked beside it. The
   permission consists of exactly these: the kinds, the revision of the list that
   defines them, and who receives it. If one of them changes, it is over. Cortex goes
   back to showing each request, and says so where it was given.
3. **More careful than somebody who looks.** Nothing goes without being read if
   something in it looked like a secret and had to be taken out, while the screen is
   shared, or while Cortex is paused. A note of the person's own never goes this way,
   because there is nobody to write one.
4. **One request for one suggestion**, within the limit in dollars, and only after the
   gate has let the suggestion through. If the answer takes longer than eight seconds,
   or has no step that Cortex can take back, the card comes with the step of the rule.
5. **What went is kept, on this Mac, for a week**: when, about what, to whom, every word,
   what it cost and what came back. It is listed under the switch, and one press there
   erases it. Taking the permission back does not, because whoever does that may want to
   read what went.
6. **It is taken back with one press.** A request that has not left does not leave. One
   that is on its way is broken off, and its answer is thrown away.
7. The permission belongs to one Mac, like the key. The other Macs do not learn of it.

## Consequences

- With "Go ahead", there is one press between something that happened and help with it.
- Somebody else's words, such as the title of a page, go to Claude without having been
  read by the person. Claude's answer can still do nothing but fill in the one step on
  the card, and that needs their press.
- The list of what went shows what ADR 0004 showed before, afterwards. That is less, and
  the page says so.
- Cleaning cannot find every secret. Whoever works with things that must not leave the
  Mac leaves the choice where it is, or leaves Claude off.
