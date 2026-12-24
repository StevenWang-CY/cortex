# Does speaking help?

A protocol for a study that nobody has run. Cortex can draw lots, write down what came of
each, and work out the difference. Everything else a study needs is up to whoever runs it.

## The question

Cortex speaks when one of [four rules](../adr/0012-suggestions-come-from-what-happened.md)
has noticed something: the same error for eight minutes of work, a third failed attempt,
ten minutes somewhere else, eight pages in four minutes. These numbers are judgement. They
leave one question open: at such a moment, is it better to say something, or to be silent?

To compare people who took a suggestion with people who did not answers nothing, because
they chose. Chance has to choose. This design is called a
[micro-randomised trial](https://pubmed.ncbi.nlm.nih.gov/26651463/) (Klasnja and others, 2015).

## What Cortex does

1. **A moment.** A rule has noticed something that has a step and was not said in the last
   four hours. Suggestions are switched on, and somebody is there. Their hands rest, they have
   finished something, or it has waited for four minutes. And nothing speaks against it: no
   pause, no quiet hours, no call, no slides, nothing said in the last ten minutes, and the
   limit of the hour is not reached.
2. **A lot.** One time in two the card comes, and one time in two nothing does. Silence
   uses up the limit, the ten minutes and the four hours as a card does, so that these are
   the same afterwards. One thing is not: a rule whose card somebody has let pass three times
   in a row falls silent for two days, and then for longer, and silence cannot be let pass.
3. **Five minutes.** Then the same is looked at on both sides: how many errors are in
   sight, and what has become of the card, if there was one.
4. **A row.** The rule, the number of tabs and of errors, the hour (UTC), the lot, and what
   came of it. No title, file, goal or address.

A lot is a keyed hash of the study, the moment and a counter. Whoever has the seed can
draw every one of them again.

In ordinary use there is none of this, and no window can switch it on.

## The number, and what is wrong with it

What came of a moment is one number between −1 and 1, half and half:

| Half | On which side | What it is |
| --- | --- | --- |
| What became of the card | only where one came | done 1, not answered 0, turned down −½, taken back or failed −1 |
| How many errors have gone | on both | (before − after) / (before + 1) |

The first half says that people press a button, and not that it helped them. After silence
it is always 0. So the whole number favours speaking as soon as people like to press, and
it must not be the answer. The second half is the same on both sides, but it is rough. It
counts the errors of the file in front of the editor, so whoever goes to another file has
got rid of them. And it says nothing about three rules of the four: whoever was watching
videos has no error in sight. Both halves are in every row under names of their own,
`outcome_signal` and `errors_signal`.

A study that is to be believed therefore has to ask people the same thing on both sides,
at moments that chance has chosen. Cortex cannot do that yet.

## Laying it down

A study is described by [settings](../../cortex/docs/configuration-reference.md), in the
environment or in `~/Library/Application Support/Cortex/.env`:

```sh
CORTEX_EVAL__POLICY=research_randomized
CORTEX_EVAL__RESEARCH__ENABLED=true
CORTEX_EVAL__RESEARCH__STUDY_ID=does-speaking-help
CORTEX_EVAL__RESEARCH__STUDY_EPOCH=p01-pilot
CORTEX_EVAL__RESEARCH__CONSENT_VERSION=consent-1
CORTEX_EVAL__RESEARCH__SEED_HEX=THE 64 DIGITS OF openssl rand -hex 32
CORTEX_EVAL__RESEARCH__ANALYSIS_SEED=73
```

If a name or the seed is missing, Cortex does not start. A fingerprint of all of it is in
every row, together with the rules for what counts and what is left out. Whoever changes
anything begins a new epoch, and rows of another epoch are not exported with it.

A row does not say whose it is. Give every person an epoch of their own.

## Taking the rows out

`POST /research/mrt/export` on port 9472, with the key of this Mac, takes the whole
description of the study and the words `EXPORT CONSENTED RESEARCH DATA`. If the
description is not the one the study runs under, there is no file. Otherwise it is in
`research-exports`, beside the database, with a checksum. It is never written over.

`POST /research/mrt/analyze` takes the name of that file and nothing else. It works out the
difference with weighted and centred least squares
([Boruvka and others, 2018](https://arxiv.org/abs/1601.00237)), with an
interval from drawing whole sessions again. A row does not count if Cortex was paused when
the five minutes were over, if it was started again in between, if the Mac slept through
that moment, or if another suggestion fell into them. It stays in the file, with the reason.

The interval is about the sessions of one person. For several people the person is the
unit, and to put them together is up to whoever runs the study.

## Before the first person

- **Permission.** An ethics committee has decided, and there is a consent for the study
  alone. People can pause, look into the file, and leave. "Erase everything" erases their
  rows too. Without that they stay, longer than anything else Cortex keeps.
- **How many.** Nobody knows how often a rule finds something on an ordinary day. Count
  that for some weeks, then find the number of people by simulation, with what you
  think can happen, and not from what you have seen.
- **Everything in advance.** The question, the measure, who and what is left out, and the
  analysis are written down where others can see the date. What was chosen after looking
  at the rows is another study.
- **One thing at a time.** If Claude is switched on it may write the cards, and a row does
  not say so. Have it on for everybody or for nobody.
- **All of it told.** How many rows were left out and why, how often a card never came, how
  much people were interrupted, and what happened to those for whom it did not work.

A difference between speaking and silence says nothing about anybody's focus, health or
worth, and nothing about people unlike those who took part.

## Two other questions

- Do people feel that they were with one thing when the line of the day is heavy? Nobody
  has asked. The [model card](../model-cards/focus-and-strain.md) says how one person
  can find out for themselves.
- Does the camera read people at work as well as people who sit still? The
  [report about it](camera-qualification.md) says what was tried.
