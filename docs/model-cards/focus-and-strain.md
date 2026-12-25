# Model card: focus and strain

It knows how long somebody has been with one thing, and which facts say that something
is hard going. It does not know whether they were focused, or how they felt. So Cortex
says "with one thing", and never more than that: in about one case of five, even a long
stretch of it held more than one task.

| | |
| --- | --- |
| Code | [`cortex/services/estimate`](../../cortex/services/estimate/__init__.py), and [`cortex/services/watching`](../../cortex/services/watching/__init__.py) for the camera and the answers |
| Fitted to data | one number, the middle of real work, on RLKWiC (CC BY 4.0). The rest is judgement, and what each person's own answers teach, on their own Mac |
| Measured by | [`research/focus-and-strain`](../../research/focus-and-strain/README.md) |
| Way back | "Estimate focus and strain" in Settings. Off, it estimates and writes down nothing |

## What it says

- **How undivided the last five minutes were**, by the time that each thing was in front:
  1 for one thing, 0.5 in the middle of real work. A thing is a repository, a document or
  a site. A terminal belongs to the work before it, and so does a page that helps, for ten
  minutes.
- **With one thing**, but for looks elsewhere of up to a minute and a tenth of the time.
  After ten minutes Cortex holds back what can wait.
- **Hard going**, where it can be pointed at: the same error for eight minutes of work, a
  second failed attempt, or the person's own word, which holds for two hours.
- **Nothing**, where nobody can tell: away, on a call, paused, less than three of the five
  minutes known, or a browser or editor that does not say what it shows.
- **What is usual** in each half hour of their day. Mail, films and games do not count for
  that, and neither do they for a goal.
- **Elsewhere**, if the camera is open while they work and their face has been turned to none of
  their screens for more than a quarter of a minute. That time is with another thing.
- **"This looks like one of your hard half hours"**, if their own answers have taught it and it has
  [proven itself](#what-their-answers-teach). For most people it never will.

It chooses when Cortex speaks, how heavy the line of the day is, and which fact stands
under it. It starts nothing.

## How well it does

In brackets: where the number lies in 95 of 100 draws of people. Five are too few for that,
so of them the lowest and the highest are given.

| Question | Found | By chance | Among whom |
| --- | --- | --- | --- |
| Does it tell five minutes with one task from five with several? | 0.68 [0.63, 0.73] | 0.50 | 24 people writing reports in a laboratory. Somebody else noted the task |
| The same with tasks they had named themselves | 0.72, from 0.60 to 0.80 | 0.66 | five people at their own work, up to two months: too few to be sure that it is more than chance |
| After ten minutes with one thing, had the last quarter of an hour been one task? | 79 % [71, 86] | 56 % | the same 24. After twenty minutes 80 % [67, 90], among 17 of them |
| Is the next quarter of an hour one of their most undivided? | 34 %, from 24 to 43 | 25 % | the five |
| After "hard", is it hard again within two hours? | 44 % [40, 47] | 25 % | 133 people, asked how calm and pleasant they felt. The next day 30 % |

It describes what has just been, and hardly what comes next. The laboratory is SWELL-KW
(CC BY-NC-SA 4.0). That was only used to test, and no number in the program is from it.
There the estimate was told each touch of the log. With one touch a minute instead, or with
other minutes of the same hours, the first number is between 0.66 and 0.69.

Of the five nobody noted keys. If they sat at their desks all the time, the middle of real
work is 0.41, and for 22 % of it they had been with one thing for ten minutes. If only a
change of the window shows somebody, it is 0.64 and 4 %.

## What their answers teach

Whoever wants it is asked now and then how the last half hour was: easy, as usual or hard. From
these answers, and from what was measured before each, Cortex learns on this Mac to foretell the
next one. Before each answer it notes what it would have said. It shows a guess only once these
have been better than two simple rules, by more than chance would do: always the answer they
give most, and always the last one.

It was tried on open data, at last on people on whom nothing had been decided.

| Among whom | Right | More than with the most frequent answer | More than with the last one | It ever spoke for |
| --- | --- | --- | --- | --- |
| 132 with a watch on the wrist | 66.7 % | 1.3 [0.7, 2.0] | 2.3 [1.2, 3.4] | 2 in 100 |
| 16 who log their sport | 64.3 % | 2.2 [0.9, 3.6] | 2.6 [0.5, 4.9] | 9 in 100 |
| 123 at their own computer | 51.3 % | 0.9 [0.1, 1.8] | 2.4 [1.2, 3.7] | 6 in 100 |
| 48 students with a diary | 62.0 % | 3.4 [2.1, 4.8] | 4.8 [2.4, 7.3] | 22 in 100 |

- Whoever knew beforehand which of the two rules suits a person better would beat it by 1.2
  points [0.6, 1.9] among those with the watch.
- **What was measured helped little or not at all.** The pulse brought 0.1 points [−0.2, 0.4], the
  pointer −0.1 [−0.6, 0.4]. What it knows, it knows mostly from the answers themselves.
- **So silence is the usual case**, and *Focus and strain* says how it stands. For people whose
  answers have nothing to do with what is measured it speaks by chance for about 1 in 80 a year.
- **No open data have what a camera sees beside such answers.** What an open camera is worth
  here is unknown. Cortex finds that out for each person: it goes through the same answers without
  the camera's numbers, and says whether these have helped, once there are enough.
- **What follows from it** is that a break is offered after fifty minutes instead of ninety. It is
  never one more, and their own word goes before it.

It foretells an answer. It does not measure stress, tiredness, health or how well somebody works.

## What the camera reads of them

How often its pulse and its breath are right is in [the
report](../research/camera-qualification.md). None of it says how somebody feels:

- **Pulse.** Even with a strap around the chest, a quarter of an hour that is eight beats faster can
  be told from the heart's own swing in only 31 cases of 100 [24, 42], if one in twenty may be wrong.
- **Closed eyes.** The lids were closed for more of the time in the drowsy than in the alert video
  of 21 of 23 people. But a limit of five points above the own usual finds only 4 in 10 of the
  drowsy ones, and 6 in 100 [2, 20] of the sittings of people who were alert are beyond it too. So the
  page says for how much of the time they were closed, and since when that is more than usual, and
  nothing about being tired.
- **Which way they look** was tried on people made up by a program, and on nobody else.

## Where it is blind

- **Whether it is the right thing.** A film is undivided too. What was in front told the
  stretches that people had marked as a distraction no better than a coin: 0.46 [0.31, 0.59].
- **Whether anybody feels focused** when it says "with one thing". Nobody has asked.
- **Working beside agents that write code.** Whoever waits for one for some minutes touches
  nothing, so it mostly says nothing. Three repositories in the windows of an editor count
  as divided, and the same three in one terminal as one thing. Many work like that now, and
  no data show it.
- **Anything without a touch.** After two minutes nothing is known, or after five where
  something is read. Whoever has in front of them what keeps the display awake, a film or a
  lecture, counts as being there for half an hour, whether or not they watch it.
- **Safari, and every browser or editor that is not connected**, also one that nobody here has
  heard of. A minute there ends a piece.
- **Work made of several things**, such as a table and the mails that fill it, and sites
  that nobody has sorted yet. That counts as divided.
- **The first week.** What is usual needs five days.

## What it must not be used for

To judge, rank or watch anybody, or to say anything about stress, health, attention or how
well somebody works. It stays on this Mac and is forgotten with the day it belongs to. In
the European Union it is forbidden to infer emotions at work from typing or from a face.
This does neither, and must not begin to.

## Tried and left out

| What | What it brought |
| --- | --- |
| Every program and page for itself, nothing joined | 0.71 instead of 0.68 in the laboratory, 0.03 [−0.02, +0.07] more. But then an editor, its terminal and the page that explains an error are three things |
| The rhythm of the keys | 0.57 [0.49, 0.65] alone. All that hands do, beside what is in front: −0.04 [−0.08, −0.01] |
| Keys and pointer, for strain | r = −0.26 [−0.48, +0.06] in the laboratory, the pointer 0.00 [−0.03, +0.03] in everyday work |
| The pulse at work, for strain | r = −0.01 [−0.11, +0.08], measured on the body |
| The face | −0.03 [−0.07, +0.02] for focus, r = +0.06 [−0.18, +0.30] for strain |
| Each person's own usual | 0.65 instead of 0.73 |
| A filter over the windows | 0.66, 0.70 and 0.71 over 5, 15 and 30 minutes, instead of 0.71, 0.69 and 0.72 |
| Trouble at the pointer in the last half minute (DUX) | 0.70, but the place in the form that people filled in gives 0.75 alone, and this adds 0.018 [−0.004, +0.040] |
| How a person's word fades, as a model | an error of 0.180, where always saying one in four has 0.182 |
| The two hours of the day in which somebody is deepest | nothing about any of the five, and three of them never had the ten days for it. The usual day shows as much without a word |
| The program without its page or project | at their own work r = 0.35 instead of 0.59, with how the half hour turned out. In the laboratory nothing was lost |

## How to find out for yourself

Choose ten half hours of your last two weeks by chance. For each write down whether you
were with one thing, before you look at the line on *Days*. If it is no heavier where you
said yes, switch it off. There you can also say that a stretch was not one thing, was hard
or was easy. Your word counts.
