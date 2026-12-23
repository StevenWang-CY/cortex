# Focus and strain: what was measured, and in what

Cortex tells how undivided the last five minutes were, when somebody has been with one
thing for ten, and what is hard going. The scripts here measured what stands behind
that, and anybody can run them again. What it means for somebody who has to decide
whether to trust it is in the [model card](../../docs/model-cards/focus-and-strain.md).

## The data

| | RLKWiC | Mouse study |
| --- | --- | --- |
| By | M. Bakhshizadeh, [Real-Life Knowledge Work in Context](https://zenodo.org/records/11059573) | P. Freihaut and A. S. Göritz, [Longitudinal study about computer mouse usage and emotional states](https://zenodo.org/records/6559329) |
| Who | Eight people at their own work, for up to two months. Five of them long enough | 175 people at their own computers, for two weeks. 133 gave enough answers |
| What | Every change of the window in front, with its title, and which of their own tasks they said they were at | How calm and how pleasant they felt, asked every hour |
| Licence, size | CC BY 4.0, 88 MB | CC BY 4.0, 52 MB |

One number that ships comes from here: `MIDDLE` in
[`numbers.py`](../../cortex/services/estimate/numbers.py), from RLKWiC. The mouse study
shows how fast a person's own word fades. That it holds for two hours in Cortex is a
choice, made with these counts in view. Nothing of the data is in this repository, and no
number in the program comes from data with a stricter licence.

## Do it again

With Python 3.12 or later, at the root of the repository, and with an empty folder of
your choice instead of `FOLDER`:

```bash
python3 -m venv FOLDER/python
FOLDER/python/bin/pip install -r research/focus-and-strain/requirements.txt
FOLDER/python/bin/python research/focus-and-strain/fetch.py FOLDER/data
export PYTHONPATH=.
FOLDER/python/bin/python research/focus-and-strain/focus.py FOLDER/data
FOLDER/python/bin/python research/focus-and-strain/said.py FOLDER/data
```

`fetch.py` needs no account and checks what arrives. The other two take less than a
minute together and write [`numbers.json`](numbers.json), which then is the same as
before. A test in `cortex/tests/unit/estimate` compares `numbers.py` with it.

`focus.py` tells all of RLKWiC to the estimate that ships, on a clock that it turns by
hand. It tells what Cortex would be told on a Mac: the site of a page, with the kind that
the browser's extension gives it and the role that
[`roles.py`](../../cortex/services/estimate/roles.py) makes of that; the project in an
editor; and of everything else only the program. Two things are sorted by hand, because
`roles.py` cannot know them: the programs, which are for Windows, and the pages of which
only the title was noted, a fifth of the time in browsers.

## What came out

With five people the lowest and the highest say more than an interval, so RLKWiC has those.
For the 133 people of the mouse study the brackets hold in 95 of 100 draws of them.

| Question | Answer | By chance |
| --- | --- | --- |
| How divided is the middle of real work? (H, 0 for one thing) | 0.41; the five people one by one 0.55, 0.23, 0.47, 0.54, 0.37 | |
| How often was it exactly one thing? | in 29 of 100 stretches of five minutes | |
| How much of the time had they been with one thing for ten minutes? | 22 %, from 16 to 37 | |
| Was the next quarter of an hour then one of their most undivided quarter? | in 34 %, from 24 to 43 | 25 % |
| Of two moments, one with a single task of theirs and one with several, how often is the first the more undivided one? | 0.72, from 0.60 to 0.80 | 0.66 |
| How well does a moment go with how the half hour turned out? (r) | 0.59; knowing only the program 0.35 | |
| In which two hours of the day were they deepest? | nothing to say about any of them | |
| Is an answer after a "hard" one hard again? | within two hours in 44 % [40, 47], two to four hours later in 37 % [34, 41], four to eight in 31 % [28, 35], the next day in 30 % [28, 33] | 25 % |

## What it does not say

- **Not that anybody felt focused.** Nobody was asked.
- **Nobody noted keys or the pointer** in RLKWiC, and three fifths of the time lie in windows
  that stood for more than two minutes. The numbers above count somebody as there, up to a
  quarter of an hour without a change. If only a change of the window shows somebody, with
  the limits that Cortex has, the middle is 0.64 instead of 0.41, and they had been with
  one thing for ten minutes in 4 % of the time instead of 22. People touch their computer
  more often than they change the window, so the truth is likely nearer to the first.
- **The middle rests on five people**, and one of them lies far from the others. That moves
  every value a little, and neither "one thing" nor the ten minutes.
- **The named tasks prove nothing.** People chose the task in a side bar, and nobody checked
  whether they always thought of it. A task could only change where the window did. So even
  tasks that are moved along the notes, and say nothing about them any more, are told apart
  at 0.66. For four people the real ones do better than that, by 0.07 to 0.12, and for the
  fifth worse. All of it rests on 260 minutes with several tasks.
- **Ten days are needed** for the two hours of the day. The five people had 10, 12, 4, 7
  and 2 on which enough was known of the same two hours.
- **The answers of the mouse study are about calm and pleasant**, not about effort. That
  the quarter with least of both stands for "hard" is our reading.
