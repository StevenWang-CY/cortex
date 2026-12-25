# Privacy

Cortex watches how you work, and what it sees stays on your Mac. Two things let some of it
out, and both are off until you switch them on: Claude, and a link to another Mac of yours. If
you open a search that Cortex offers, its words go to the search engine, as they always do. There
is no account and no server of ours, and nobody counts how you use it.

## What it reads

macOS asks you about the camera and about nothing else in this table, because the rest needs
no permission. So it has to be said here.

| From | What exactly | What for | What is kept |
| --- | --- | --- | --- |
| Keyboard, mouse and trackpad | How many seconds ago you touched them last. Not which key, not how many, not where the pointer is. | Whether you are there, and whether your hands rest | When you were at this Mac |
| The program in front | Which one it is, what kinds of files and links it opens, and whether its window covers the display | How long you stay with one thing | How undivided each five minutes were, and each quarter of an hour or more with one thing. A digest stands for the thing, not its name. |
| macOS | Whether the Mac is locked or asleep, which programs use a microphone, whether one keeps the display awake and whether it is the one in front, and whether others can see the screen | To be silent then, to show others no words, and to count a call or a film as time at your Mac | Nothing |
| Chrome or Edge, once connected | Title, site and kind of each tab, when it was in front, and a fingerprint of its address. A site that you have named yourself for *Stay on this* is of the kind that distracts. Of a page that has to do with letters, money, health or passwords, going by its address, only that there is one. Of a private window nothing. | To notice when you go round in circles, and to find a tab again | Nothing |
| Thirteen sites to learn on, such as YouTube, Coursera and MDN | Address and title of the page, and how far you are | To offer it again later | 200 pages, in the browser, for 90 days |
| LeetCode | Which problem it is, its topics, how many attempts failed, and how the last one was judged. Not your code. | To offer a page about the method | Title and address of the problem, among those 200 pages |
| VS Code or an editor made from it, once connected | Path, repository and branch of the file in front, the lines in sight, the function you are in, errors and warnings. Also that something was saved, has ended or has failed. Of a file that Git ignores only its path and lines, and of one you never saved nothing. | To notice an error that stays, and to lead you back to the place | Nothing |
| The same editor | The code in sight, unless you switch off *Share Editor Content* in its settings | For a request to Claude, and for nothing else | Nothing |
| The camera | Whether somebody is there. If you ask for more: your breath and pulse, which way your face is turned, and whether your eyes are closed | [See below](#the-camera) | Nothing, unless it looks while you work. Then a row of numbers for each five minutes |

What you write into Cortex itself it keeps: your goals, and what you say about a stretch of the
day. And in three cases it writes down the name of something you worked on:

- **With a goal** stands where you were with it last: the file with its repository, path and line, or the
  title and address of a page on one of the sites to learn on.
- **With a suggestion** stands its first sentence, which can name a site or a problem, and what
  it offered: the address of a page, the words of a search made from the error, the title of a
  tab, or a file and its line.
- **With a request to Claude** stands every word that went.

Never read are the text of a page, a terminal, what is on the clipboard, any sound, and pictures
of the screen. To see whether its extension is there, Cortex looks into the lists of extensions
that a browser and an editor keep.

### The camera

It is closed until you want something of it. There are four such things. Its light is on each time,
Diagnostics notes it, and all but the first are in Settings, *Camera*:

- on the breathing screen, which you can open for a break, if you switch on *With the camera*,
- when you press *Look for a minute*,
- if you switch on *Check that you’re there*, at most twice an hour for two or three seconds, when your
  hands are still and the answer matters,
- if you switch on *Look while I work*, for as long as you are at this Mac, and on battery for one
  minute in five.

No picture is written down or sent, and each is gone within seconds. For the first three the numbers
are in the window in front of you, and Cortex remembers the last ten pulses until it ends.

While it looks as you work, each five minutes leave one row: for how long it could see, whether you
were there and looked at a screen, your pulse, your breathing, and for how much of the time your
eyes were closed. The page draws today from them. They stay on this Mac, go to no other one, into no
study and to nobody’s Claude, are kept as long as the day, and go with it. *Erase what it knows*, in
*Focus and strain*, erases all of them. What nobody reads from it is how you feel, because
[it isn’t there to be read](model-cards/focus-and-strain.md).

It closes when you leave, once you have been with your phone or at another of your Macs for five
minutes, on a call, beside a film, and while the Mac is locked or Cortex is paused. If a program does
not say what it plays, as Safari does not, Cortex takes it for a film. The camera of an iPhone is
never used.

## What it keeps, and for how long

| What | For how long |
| --- | --- |
| Your days: when you were at this Mac, and when Cortex spoke | 180 days |
| Sessions: from when to when, the goal, each suggestion and what became of it, breaks | 180 days |
| What it estimates of [focus and strain](model-cards/focus-and-strain.md), what the camera read while you worked, and what you said about it | as long as the day |
| Suggestions: what was offered, when you agreed, what was done and taken back | 90 days |
| For which reasons it has spoken, and whether you wanted that | 28 days |
| Where you left each goal | 28 days |
| Your goal, and the fifty before it | until newer ones take their place |
| What went to Claude, and what came back | 7 days, the latest fifty |
| What you have set, what is used of your limits, and a word on what came of the last request to Claude | until it changes |
| Which browsers and editors have been here | 90 days after the last visit |
| For *Stay on this*: sites that you have named yourself, and those that you always let through | in the browser, until you change it |
| The day as a new tab drew it last, with your goals and what you could go on with | in the browser, until the next one comes |
| Which page or file was opened for you, so that it can be closed again | in the browser and in the editor, 30 days at most |
| Copies of all this from before an update that changed its form, without what it estimates and what went to Claude | 180 days from that update. A day in there can be twice as old by then |
| Notes about projects and about the end of a day that versions up to 0.6 have written | 180 days |
| Its log, which names no page, file or goal | the latest 10 MB |

## What leaves your Mac

### To Claude

Claude is asked about two things only: an error that stays, and a problem that you do not get past.
Two kinds of things can go with that.

| Kind | What goes | When |
| --- | --- | --- |
| *What Cortex noticed* | the error, with the name of its file and the line, or the problem, its topics, how many attempts failed and how the last one was judged; and what Cortex would do about it | always |
| *The code in sight* | at most 3,000 letters of the lines around the error, the name of the function they are in, and up to three more errors there | if you switch it on |

Never your goal, your tabs or their titles, nor which program is in front. Cortex's own instructions
go with it, the same for everybody. Folders are cut off a path, and an address loses what stands
behind its question mark. What looks like a key, a password or the number of a card is taken out.
Not every secret looks like one, so read what goes.

In Settings, *Claude*, there are two ways to ask:

- **Show me each request.** This is how it begins. Press *Ask Claude* on the card, and you see
  every word. Nothing goes before you press *Send it once*.
- **Go ahead.** You read an example, and allow requests like it. From then on Cortex asks before the
  card comes. That ends when you take it back, and by itself as soon as more would go than in the
  example, somebody else would get it, or it would be kept for longer. A request in which something
  looked like a secret stays here, and so does every one during a pause or while others can see the
  screen.

*What went in the last seven days*, on the same page, has every word of it, what came back, and what
became of that.

It goes to Anthropic, Amazon or Google, whichever you have chosen. How long they keep it is theirs
to say, and stands beside each request. On 24 December 2026 they said this:
[Anthropic](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data)
deletes it within 30 days, except what breaks its rules or what a law tells it to keep.
[Amazon](https://docs.aws.amazon.com/bedrock/latest/userguide/data-retention.html) and
[Google](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/vertex-ai-zero-data-retention)
keep what goes to Claude Opus 5.6 for up to 30 days, and do not say so of Sonnet and Haiku.

Cortex asks Anthropic whether a key works when you paste it. If it did not, Cortex asks again before
each request that you have not read. Nothing of yours goes with that question.

### To your other Macs

| What | When |
| --- | --- |
| The name you gave this Mac, what kind it is, and its version of Cortex | always |
| Pauses, quiet hours, and your limits for suggestions and for money | always |
| When Cortex spoke, never why, and what Claude cost in each hour | always |
| When you were at this Mac, and from when to when each session went | unless you switch off *Your day and its totals* |
| Your goal and earlier ones | unless you switch off *Goals* |
| Up to five open pages with title and address, and the file in front with its place in the repository, its line and branch | if you switch on *Open tabs and file*; the latest only, and for one day |

Of the open pages Cortex leaves out mailboxes, banks, sign-ins and whatever is in your own network,
as far as it can tell that from the address.

All of it is locked on the one Mac and opened on the other. The relay between them can read none of
it. It sees [who connects, when, and how much is sent](linked-macs.md#what-the-relay-sees). The
other Macs keep days and sessions for 92 days.

### When you press something

A suggestion that you accept opens a page or a search in your browser, and the site sees you come
like anybody. *Report a problem* in Diagnostics opens a form on GitHub, where everybody can read
what you send. *Copy a report* puts together what belongs there: versions, what is connected, and
the last twenty things that happened to Cortex. It names no Mac, page, file or goal.

### Never

What the camera sees, what Cortex estimates of focus and strain and what you said about it, the
text of a page, the folders on your disk, your keys, and permission to change anything.

## Stopping it

- *Pause*, in the menu bar and on Today, stops the reading. Cortex then asks neither browser nor
  editor, and of the Mac only whether others can see the screen or you are on a call. The day has a
  gap there.
- *Estimate focus and strain*, in Settings, *Focus and strain*, can be switched off for good. What was
  kept until then stays, until you erase it.
- *Look while I work* and *Check that you’re there*, in Settings, *Camera*, can be switched off again. For
  good, the camera can be taken away in System Settings, *Privacy & Security*, *Camera*.
- Without its extension a browser or an editor tells nothing. Remove it there.

## Erasing it

*Erase everything*, in Settings, *Privacy*, erases your days and what was estimated of them, your
goals, sessions and suggestions, what went to Claude, and the copies Cortex had made for itself.
Then it writes its file anew, so that nothing is left in a corner of it. Connected browsers and
editors erase what they keep at the same time, and one that is closed does it when it comes back.

If your Macs are linked, you choose. *Erase it on all my Macs* reaches the others as soon as they
are connected, and the relay throws away what had it in it, after a month at the latest. *Erase it
on this Mac* ends the link of this one, and the others keep what they had from it.

What you have set stays, and so do your keys, what is used of your limits, that word on the last
request, and the log. Some things it cannot reach:

- a backup, also one that Time Machine has made
- a copy that you have saved somewhere
- a Mac that was unlinked, which keeps what it had
- what Anthropic, Amazon or Google still has of a request to Claude
- your browser's history, and what a site or a search engine knows of your visit

*Erase this day*, at the foot of its page in *Days*, takes what was kept of one day: its hours and
what was estimated of them, its goals, sessions and suggestions, and what went to Claude. Browsers and
editors erase the pages that you were on last on that day, and how to take back what was changed on
it. A day ends at four in the morning, or once you have stopped after that. Of today it takes what
was until now. A goal that you were at on another day too stays with that one, and the one you have
now goes on. If your Macs are linked, the day goes on all of them. Copies from before an update hold
it as well. Nobody can take one day out of them, so they go whole.

A few times and numbers of that day stay, and they do not say what you did: when Cortex was paused, what
Claude cost in each hour, and for half a year from when to when you have had something erased, so
that a Mac which comes back late hears of it.

*Erase what it knows*, on the page *Focus and strain*, takes the estimates and leaves the days.
*Erase it*, below what went to Claude, takes that. A suggestion that Claude has written keeps its
words, like any other. A session is a file of its own, and you can delete it like any other.

## Where it is

Nearly all of it is in `~/Library/Application Support/Cortex/Data`: the database `cortex.sqlite3`,
the folder `sessions` with a readable file for each session, and the copies in `migration-backups`.
If the database was ever damaged and you have begun with an empty one, the old one lies there too,
for 180 days, or until you erase everything. Other accounts of this Mac cannot open that folder, unless
they are an administrator's. Cortex does not encrypt it: that is for FileVault, in System Settings,
*Privacy & Security*.

Your key for Claude and those of the link are in the Keychain, under `cortex.anthropic`,
`cortex.bedrock` and `cortex.link`. The other places are in the table about
[removing Cortex](setup.md#removing-it). *Save a copy*, on the page *Privacy*, puts all that is kept
into one file that you can read.

To check this page, days were played on two linked Macs, with the app, both extensions and a relay as
they are, and a small server in the place of Claude. Each goal, page, file, error and answer had a word
of its own. Then every file of both Macs was searched for them, the log, what browser and editor keep,
what the relay had, what had gone over each connection, and what had reached Claude; and once more after
one day was erased, and after everything was. What protects all this, and against whom, is in
[Security](../SECURITY.md).
