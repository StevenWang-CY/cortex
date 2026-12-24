# ADR 0013: Focus is what happened, and strain is what can be pointed at

- Status: Accepted
- Date: 2026-12-24
- Supersedes: [ADR 0008](0008-qualified-camera-physiology.md), except for what was measured
  about its estimators, and the rules of [ADR 0001](0001-conservative-support-inference.md).
  The claim boundary and the abstention of ADR 0001 stand.
- Amends: point 4 of [ADR 0012](0012-suggestions-come-from-what-happened.md)

## Context

Cortex has always estimated how somebody is doing, by rules that nobody had held against
anything. Held against sixty-four hours of twenty-five people at work they said nothing for
four fifths of the time, and nearly never "in flow" about somebody who types fluently in one
window. For this Cortex listened to every key and every movement of the pointer, under a
permission that would also have let it press keys.

Before building it anew we looked at what can be known, in the literature and in open data.

- **Strain cannot be read from hands, pulse or face.** For people a model has not seen, keys
  and pointer go with what they say about their stress at r = −0.26 in the laboratory and
  0.00 in everyday work (6,590 answers). Four data sets with a pulse measured on the body
  show nothing that could be used at a desk. The face adds nothing.
- **What people say about themselves is worth more, and it fades.** After a "hard" answer a
  later one is hard again in 44 of 100 within two hours, in 31 after four to eight, and in 30
  the next day. By chance it would be 25. A model that turns such answers into a value for
  every minute does no better than always saying one in four.
- **Whether a stretch of time was undivided can be told from what was in front.** Of two
  moments, how five minutes were spread over the things in front picks the one that an
  observer had called "one task" in 68 of 100 cases [63, 73], where 50 is guessing. After ten
  minutes with one thing, the last quarter of an hour had gone to one task in 79 of 100
  [71, 86], against 56 at any time. The rhythm of the keys adds nothing to that. Without the
  page or the file, knowing the program alone, nothing was lost in the laboratory, but two
  fifths of it was at people's own work.

A sceptic then went through all of this and ran it again. A signal that had looked good,
clicks and hops of the pointer as a sign of trouble, turned out to follow the form the people
had been given to fill in, and not the people. It is not used.

The numbers, how they were measured and what they do not say are in the
[model card](../model-cards/focus-and-strain.md).

## Decision

1. **Focus is how undivided the last five minutes were**: how the time was spread over the
   things that were in front. A thing is a repository, a document or a site, and a page that
   helps with it belongs to it. One thing is 1, and what is in the middle of real work is 0.5.
   It is a fact about what was in front, not about a mind, and the scale is the same for
   everybody: measured against each person's own usual it told *less*. Where the browser or
   the editor does not say what is in it, the time is unknown. That holds for one that nobody
   here has heard of as well: what a program opens, `http` or source code, it tells macOS.
2. **"Deep" is one comparison of two times**: they have been with one thing for ten minutes.
   Then a break has to wait, and so has an error that they write past, which means that nothing
   they ran has failed since. In words Cortex speaks of time "with one thing", and only once it
   is long.
3. **Strain is not estimated. It is pointed at.** There is the same error for a long time,
   there are attempts that fail, and there is the person's own word, which holds for two hours
   and is quoted. Without any of these Cortex says nothing about it, and that is most of the
   time. Only that word moves something forward: an error is spoken of after five minutes
   instead of eight, a problem after the second failed attempt instead of the third, and a break
   is offered after fifty minutes instead of ninety.
4. **Nothing is said in the middle of a line.** Everything waits until their hands have rested
   for ten seconds. What helps with the task may come a little sooner, when they have saved,
   when a run has ended or when an attempt was judged, if they have done nothing since.
5. **The estimate chooses, the facts speak.** It decides when something is said, which of
   several facts is worth a line, and how heavy the day's line is drawn. It starts nothing.
   Every sentence and every caption is a fact that can be checked. There is no score, no level
   and no gauge, and nobody is told that they are stressed.
6. **Nobody's keys are listened to.** macOS tells anybody without a permission how many
   seconds ago something was pressed or moved last, and Cortex asks for no more than that.
   Which program is in front it tells as well; which page or file, the browser and the editor
   say.
7. **Unknown is unknown.** Away, locked, on a call and paused are not undivided time. Where too
   little was seen the line stays even, and an even line says nothing.
8. **The person has the last word.** They can say that a stretch was not with one thing, or was
   hard going or easy. Nobody asks them while they work.
9. **It stays on this Mac.** It goes to no other Mac, into no study and into no request to
   Claude. It is kept as long as the day it belongs to, and is forgotten with it.

## Consequences

- Cortex works without any permission of macOS. The only one it can still ask for is the camera.
- Without the extensions for the browser and the editor there is hardly anything to tell, and
  Cortex says so instead of guessing.
- It cannot tell whether what somebody is with is the right thing. A film is undivided too.
  Only a goal they have named, and the place they are at, can say that (ADR 0012).
- So films, mail, chat and news are drawn as time at the Mac, and evenly. They count neither
  to the goal nor to a long piece, and nobody is sent back to them, unless a word of the goal is
  in their name.
- What somebody's weeks have in common is drawn as their usual day, and nothing is concluded
  from it. The two hours in which they were deepest could not be told of any of the five
  people.
- The open data are twenty-five people writing reports in a laboratory and five people at
  their own work for two months. Nobody has asked whether people feel focused when Cortex says
  that they were with one thing, and nobody has measured it for somebody who writes code beside
  an agent, or in Chinese. That is why it only chooses.
- In the European Union it is forbidden to infer emotions at work from the way of typing or
  from a face. Cortex does neither, and shows what it knows to nobody but the person.
