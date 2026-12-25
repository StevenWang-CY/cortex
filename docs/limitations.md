# What Cortex cannot do

Nobody has shown that Cortex helps anybody. How one could find out is
[written down](research/does-speaking-help.md), and nobody has done it. Cortex is no medical
device, and it knows neither how you feel nor how well you work.

## What it notices, and what it misses

It speaks for four reasons. The numbers in them are judgement, not results.

| Reason | What it goes by | What it misses or gets wrong |
| --- | --- | --- |
| The same error for eight minutes of work, or twenty if you stay with one thing and nothing you ran has failed | errors that VS Code, or an editor made from it, marks in the lines in sight | What a terminal or another editor shows. An error that was there when you opened the file, and all of them in a file with more than five. One that you leave there on purpose counts like any other. |
| A third failed attempt, or a second one twenty minutes after the first | a problem on LeetCode, and how it is judged after you have submitted: a wrong answer, an error, or too much time, memory or output | What does not compile counts for nothing, and after a pause the count begins again. For some topics Cortex has no page. LeetCode lets no program look at its pages, so nobody has seen this work on the real site. |
| Ten minutes somewhere else. Twenty if it is videos, after a break or after fifty minutes of work | a goal you have written down, fifteen sites it knows by name, such as YouTube, Reddit and Slack, and those you have named yourself for *Stay on this* | If no word of your goal is in the title of the page, the video that explains your problem counts as somewhere else, and so does a colleague who needs you. Any other site never counts, nor does one that you always let through. Once you were away for half an hour, nothing counts until you have begun again. |
| Eight pages in four minutes | the tabs of Chrome or Edge, and one among them that you had stayed with | Whoever goes through what a search has found does the same, and nothing is wrong. |

Once a day it may also offer a break: after ninety minutes without one. If you stay with one
thing it waits until you look up from it, if only at your mail, or for a hundred and fifty. If you
took it, there may be another two hours later. It counts as one of the hour's suggestions, and all
of that is judgement too. For Cortex a break is five minutes without your hands. A talk in the
kitchen counts, and so does a paper that you read on the screen without touching anything. A call
is no break, also if you only listen, but after two hours without a touch Cortex takes you for
gone.

A program that plays something keeps the display awake. If it is the one in front, Cortex believes
that you watch it, for up to half an hour without a touch, and the line of your day goes on. So a
film that you have left running over lunch puts half an hour on it. A film is a break all the same,
and a lecture with a word of your goal in its title is work. If a program lets another one play
for it, Cortex cannot tell, but for Safari. And of most players and of every browser that is not
connected it does not know whether it is a film or a lecture. Then it offers no break and asks
nothing meanwhile, and an open camera closes.

If you say that it is hard going, it speaks of an error after five minutes and of a problem
after the second attempt, and offers the break after fifty minutes.

In Safari and Firefox Cortex sees that a browser is in front, and nothing more. It is the same
with an editor that is none of those made from VS Code, such as Xcode. Private windows it leaves
alone.

It also has to guess when to be silent. While a program listens to a microphone it says nothing,
unless that program is for dictation. If it is one for calls, or a browser, you are on a call at
once, and with any other after a minute. So a long talk with an assistant is a call too, and a call
without a microphone is none. A program that covers the whole display counts as slides or a film.
An editor or a browser does so only while it plays something, because many people always work
like that. So Cortex may speak while you show slides in the browser, unless they keep the display
awake, a microphone is in use or the display is mirrored.

## Focus, strain and the camera

Cortex knows how long you have been with one thing. Of five minutes with one task and five
with several it picks the right ones in 68 of 100 cases, where guessing gives 50. That was
measured on 24 people who wrote reports in a laboratory; with others like them it would lie
between 63 and 73. Nobody has measured it on a Mac, on people who write programs, in
Chinese, or beside an agent that writes for them. Whether it is the right thing Cortex
cannot tell: a film is undivided too. So films, mail, chat and news do not count to your goal,
unless a word of it is in their name. A call counts to it, whatever it was about. The [model
card](model-cards/focus-and-strain.md) has the rest.

Strain it does not estimate. Keys, pointer, pulse and face say too little about it. Cortex
goes by errors that stay, attempts that fail, and your own word.

The camera was tried on recordings, and never live. Of people who had been asked to sit
still it mostly reads a pulse, and seldom a breath. One person in the recordings had dark
skin, and of them it read nothing. The [report](research/camera-qualification.md) says why
that may be.

The glance whether you are there looks for a face. In recordings it found one in each of 960
pictures, and none once the head was covered. But all of these people faced the camera. Nobody has
tried it on somebody who reads from paper or on a second display.

*Look while I work* rests on more that nobody has tried live:

- **Where your screens are** it learns from which way you look while your hands are at work. That
  was tried on people made up by a program. Of them it took a display in use for "elsewhere" in less
  than one case in a hundred, and one that they had hardly touched mostly. A phone that lies right
  under the display can pass for the display. For the first twenty minutes after each start it says
  nothing about it, and on battery for some hours, because the camera sees one minute in five.
- **The pulse of five minutes** is right within five beats for nearly everybody of whom it is told, but
  of somebody who moves a lot it is told seldom, and of dark skin perhaps never. And a heart swings
  by itself: of quarters of an hour in which nothing had happened, one in six lay five beats above
  that person's middle. So the page draws the line and concludes nothing.
- **What your answers teach** is mostly nothing. Cortex says how often it would have been right, beside
  a simple rule, and stays silent until it is better. How that was tried is in the [model
  card](model-cards/focus-and-strain.md).

## What it changes, and what cannot be taken back

It can open a page or a search, bring a tab forward, and show a file. It closes none of your
tabs, writes into none of your files and tidies nothing up, because it could not take that
back.

*Undo* is there for five minutes. After that a change is yours. And some things it does not
reach:

- **The visit.** The tab is closed again, but the site has seen you, Google has the words of
  the search, and your browser keeps both in its history.
- **What you have done since.** A tab that shows another page by now stays open, and so does
  a file that you have edited or pinned.
- **A browser that was started anew.** Cortex cannot tell its own tab from yours any more, so
  it leaves the tab open and says so.
- **A power cut** may take the last seconds of what the browser has written down. Then
  nothing is found that could be taken back.

## Claude

Switched on, Claude writes the words and chooses the step. What it writes can be wrong.
Cortex opens only pages of sites that it knows, and searches for everything else, but it does
not look whether the page is there.

It is asked about an error that stays and about a hard problem, and learns nothing else about
your work. So it can miss what somebody beside you would see at once.

Keys and passwords are taken out of a request as far as Cortex recognises them. A short
password without its name beside it can go along, and so can a mail address or the number of an
account. As long as you have each request shown to you, you can see that before anything goes. After
*Go ahead* you see it only afterwards. Whoever works with things that must not leave the Mac stays
with the first, or leaves Claude off.

No request was ever made with a real key while this was built. How good the answers are, and
what an ordinary day costs, nobody knows yet.

## Several Macs

A link is for the Macs of one person. What can go wrong and what holds anyway is in
[Linked Macs](linked-macs.md#what-we-assume). Two exceptions are known, and both let the Macs
speak or spend more than a limit allows: a Mac that was restored from a backup while it was
out of touch, and a relay that was restored from an old copy.

A day that you erase, or everything, goes on a Mac that is away only when it is back. On one that
was unlinked it stays.

All of that was tried on one Mac, in a simulator and with separate programs that were killed
at any moment. Nobody has linked two real Macs, closed a real lid in the middle of it, or put
a relay on Cloudflare. The [relay's guide](../relay/README.md#what-was-tried-and-what-was-not)
has its own list.

## Where it runs

On macOS 14 and later, with Chrome from version 121, Edge, VS Code from version 1.120 and the
editors made from it. There is nothing for Windows, Linux or a phone. It speaks English; your
goals, files and pages can be in any language.

It was built on one Mac with Apple silicon and macOS 15. The version for Intel is built and
tested on GitHub's machines, and nobody has worked with it. Edge gets the same extension as
Chrome, and nobody has tried it there.

The tests see no real display, hear no VoiceOver, open no camera and sleep through no night.
What a person tries by hand is in [the guide to releases](release.md#what-a-person-tries), and
the notes of each release say what of it was done.

## What it must not be used for

To judge, rank, watch or pay anybody. For decisions about work, school, insurance or access.
For anything about health. What Cortex shows is for the one who sits in front of it, so do not
put it on the Mac of somebody else, and do not ask anybody for their days.

If a page of this project promises more than this, that is a mistake. Please
[report it](https://github.com/StevenWang-CY/cortex/issues/new/choose) like any other.
