# ADR 0016: An open camera for whoever wants one, and what their own answers teach

- Status: Accepted
- Date: 2026-12-25
- Supersedes: point 2 of [ADR 0015](0015-the-camera-looks-when-there-is-a-reason.md), "never by the
  clock", and adds a fourth reason to its first point. The rest of it stands.
- Amends: points 3 and 8 of [ADR 0013](0013-focus-and-strain.md)

## Context

ADR 0015 closed the camera, because what it had been open for all day was not there to be read. The
first person who used that version missed it: whoever wants to see how a day went for them had lost
the one instrument that shows it, and where the camera could still be switched on was spread over
three pages. Two things that the estimate cannot tell are also in front of the camera all the time:

- **whether somebody is there.** Hands that are still say nothing. An empty chair counted for up to
  five minutes, and somebody who read for longer than that did not count;
- **whether they are with what is in front.** The program in front stays the same while somebody
  looks at their phone.

What we had measured has not changed: neither pulse nor face says how strained anybody is. What
others found says where to look instead. Among [46 people at their own
work](https://doi.org/10.1109/ACII55700.2022.9953824) a model with keyboard, camera and calendar told
stress with an F1 of 46 % for whom it had not seen, and with 68 % after fifteen days of that person's
own answers. So we looked at the answers.

- **The way a face is turned** tells screens from everything else without any setting up, if it is
  compared with the ways it is turned while a hand is at work.
- **The pulse over five minutes** can be told more often and more rightly than that of one, if every
  reading speaks and not only the sure ones. But a heart at a desk swings by itself. Eight beats more
  for a quarter of an hour cannot be told from that, not even with a strap around the chest.
- **Eyes that are closed for longer** go with being drowsy for most people, but not so that anybody
  could be told so: a limit that finds four in ten of the drowsy also catches some who are awake.
- **What a person's own answers teach** is little. Among 319 people of four open sets, on whom nothing
  had been decided, a model that learns from the first answer on was right in 51 to 67 of 100, by one
  to three points more than always their most frequent answer. A pulse from the wrist brought next to
  nothing. No open data have what a camera sees beside such answers.

## Decision

1. **One switch, off, and one page.** *Look while I work* is on the page *Camera*, with everything else
   that opens the camera while somebody works. Nobody is asked about it on the first run.
2. **It is open while they are at this Mac**, and on battery for one minute in five. It closes when
   nobody has been to be seen for a minute and a half, when they have neither touched this Mac nor
   looked at it for five minutes, and for everything for which ADR 0015 closes it. What somebody asks
   for at that moment goes before it.
3. **What it sees has three uses.** That they are there, and whether they look at a screen, goes into
   the estimate, where a look elsewhere of more than a quarter of a minute is another thing. A face is
   as good as a touch while it is turned to this Mac, and nothing otherwise: whoever is with their
   phone for long has a break, as without a camera. And of two Macs on one desk the one counts where
   the hands are, whatever the camera of the other sees. Pulse, breathing and closed eyes are drawn
   over the day, around what is usual for this person. And all of it is what their answers can teach
   something about.
4. **Every five minutes leave a row of numbers** and nothing else. It stays on this Mac, is kept as long
   as the day, and goes with it. Of a face nothing is kept from which one could be known again.
5. **Whoever wants is asked how it was.** "How was the last half hour?" has three answers, comes when
   their hands rest, at most five times a day, and goes by itself. ADR 0013 said that nobody asks
   them while they work. Without having switched it on, nobody is.
6. **What is learned proves itself before it speaks.** Before each answer Cortex notes what it would
   have guessed. It shows a guess only once these guesses have been better than two simple rules, the
   answer they give most and the one they gave last, by more than chance would do. It falls silent
   when that is over. The page says at any time how it stands, also that it cannot tell.
7. **One thing follows from it.** When a half hour looks like the hard ones, a break is offered
   sooner. It is never one more, and nobody is told how they feel.

## Consequences

- The green light is on for hours. Whoever does not want that has lost nothing against 0.7.
- The work on the pictures takes less than a tenth of a watt. What the camera draws nobody has
  measured. If it is 3 W, a working day on battery takes a tenth of a small laptop's battery, because
  it is open for one minute in five there. Plugged in it does not matter.
- In the European Union it is forbidden to infer somebody's emotions at work from their face or their
  body, for an employer and for whoever sells that to one. Cortex infers none: it says where somebody
  looks, how fast their heart goes, and what they have said themselves. Nobody else can see that or
  switch it on, and it must not be put on somebody else's Mac. This is how we read the
  [guidelines](https://digital-strategy.ec.europa.eu/en/library/commission-publishes-guidelines-prohibited-artificial-intelligence-ai-practices-defined-ai-act)
  of the Commission, and no lawyer has looked at it.
- What the camera brings to a person's own model Cortex measures for that person, and says so.
- None of this has been tried on people at their work: not where the screens are, not the pulse over a
  whole day, and not whether anybody finds the lines of use.

## What was turned down

- **A number for focus, strain or tiredness out of all of it.** Nothing we have measured carries one.
- **A model that was taught by other people.** It would speak from the first day, and be wrong about
  most.
- **The expression of the face.** It is no measure of strain (ADR 0013), and to read it is what the law
  above is about.
- **More pictures a second, to count each blink.** It takes a quarter more energy, and adds nothing to
  for how long the eyes are closed.
- **"You are tired."** Whoever is told that by a program that is right in four cases of ten learns not to
  listen to it.
