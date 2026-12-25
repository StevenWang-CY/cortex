# How Cortex looks, speaks and moves

This page is the reference for every surface: the desktop app, the browser
extension, the VS Code panel and the website. The values live in
[`design.yaml`](../cortex/libs/design/design.yaml); this page says what they are
for.

## The one picture

In 1885 Étienne-Jules Marey printed the trains between Paris and Lyon as lines, after
a method of the engineer Charles Ibry: hours run across, stations lie below one
another, a train is a stroke. In 1978
Leslie Lamport drew processes the same way to explain what "happened before"
can mean when there is no common clock.

Cortex watches one person move between several computers. So a day is a
timetable: **one ruled line for each Mac, one stroke for the person.** Where
they change Macs, the stroke leans over to the other line. A ring marks a moment
when Cortex spoke. A band of yellow highlighter stands at now.

Everything else on the page is typography and space.

## Rules

1. **Lines and space, not boxes.** A list is separated by hairlines. Only
   something that floats over another application's window has a background and
   a shadow of its own, and then it is one sheet, never a box in a box.
2. **Two inks.** `ink` for the person: their stroke, their goal, titles, the main
   button. `ink-2` and `ink-3` for what surrounds it. There are no colours for
   good, bad, calm or strained. Cortex says such things in words or not at all.
   Red is only on the press that cannot be taken back, never on the one that asks.
3. **One highlight per view.** Yellow means *now*, *here*, or *you can still take
   this back*. When a suggestion can be undone, the marker on the timetable is
   not in the same view. Selection in a menu is shown by ink and weight.
4. **At most one main button per view**, filled with ink, and none where nothing
   waits to be done. Its label names the effect: "Open it", "Resume" in a pause,
   "Start Cortex". Everything else is plain text that can be pressed.
5. **The first line is the answer.** The goal in the person's own words, or a
   short sentence. Never a slogan, a greeting or the name of the page.
6. **Nothing asks for attention.** No badges, no dots that pulse, no counters.
   No surface takes the keyboard when it appears.
7. **Words carry the state, drawings repeat it.** Every drawing has the same
   content as a sentence for those who listen. Colour is never the only sign.
8. **Unknown is said.** A missing value is not drawn as zero, and a guess is not
   drawn as a fact. "Cortex can't tell if it worked" is a complete sentence.

## Type

*Ysabeau Office* speaks: goals, sentences, names, times. The system face works:
buttons, labels, fields, explanations. Menlo appears only where a machine's own
text is quoted.

Ysabeau has a small x-height, so 16 px of it stand beside 13 px of the system
face. Its figures are lining and all of one width, which keeps a running time
from shaking. There are eight roles and no others: `lead`, `title`, `head`,
`row`, `label`, `hour`, `body`, `small` (and `press` for buttons). Headlines on a
full page scale with the window up to 84 px. Nothing is set in capitals, nothing
is letter-spaced, and italics are not used.

The lines of a headline are about equally long. In the app the first of two lines ends with
its sentence, if both are long enough then, and no word hangs alone in the last one.

A goal is in the language of whoever writes it. Cyrillic, Greek and Vietnamese are in the same
voice. Chinese and Japanese come from the system's own face at a matching weight, and so do the
other scripts. Arabic and Hebrew run as they are written, and begin at the edge at which
everything begins.

## A page

Whoever opens one is tired and wants one thing. So of each line: does it give that, and
is it said here and nowhere else? If not, it goes.

- **What comes first is seen first.** At most three sizes, one ink for what matters. There
  is more air between groups than inside them, and nothing hangs alone.
- **Everything begins at one edge**, the places of the window and the text below them. The
  largest letters are moved to the left by the air that their first one has.
- **One sentence under a headline.** What the drawing shows is not said beside it.
- **What became of a thing stands at the right**, where its place stood before: "re.match
  in the Python docs", *closed again*. So nothing breaks into another line.
- **An explanation stands once**, where the switch is.
- **A choice that was made has its mark before it**: a filled stop, as on the card when a
  step is done.
- What goes on below the edge of a window is cut by it, or by a hairline where something
  stays below. The bar for scrolling is there only while somebody scrolls.
- With *Increase Contrast*, hairlines take the next darker tone, and `ink-3` becomes
  `ink-2`. The same stands in `design.yaml` for the web.

## The timetable

[`geometry.ts`](../cortex/apps/shared/src/ui/geometry.ts) and
[`timetable.py`](../cortex/libs/design/timetable.py) calculate the same points,
held together by [`contracts/timetable.json`](../contracts/timetable.json).

- A change of Macs within 45 minutes is one movement and leans; the longer it
  took, the flatter the lean. After that it was a break, and the line is broken.
  Where it leans, it has its usual width: between two Macs somebody was at none. Beside a
  lean the weight comes slowly, so no corner sticks out of the line.
- **The line is heavier where somebody was with one thing.** An even line says nothing:
  an ordinary hour, a divided one, or nobody can tell. No stretch is drawn as poor. As long
  as the day goes on its last quarter of an hour is even, and before that the weight comes
  slowly, so nobody can watch it. Once somebody has ended the day it has all of it.
- **What was hard going is underlined**, thinly, as with a pencil, at most twice a
  day. The words below it are a fact that anybody can check: "the same error". How long
  that was, the stroke says. They begin with the stretch or end with it, and move only as
  far as something else makes them. Where there is no room there is only the line, and the
  day's own sentence has the words.
- **A press on the line means the stretch there.** The highlighter goes from now to that
  stretch, and right under the day stands what Cortex took it for, what can be said to
  that, and afterwards "Undo". It has its place in the page and covers nothing. A pointer
  that rests reads the same words. For the keyboard the line is one stop: the arrows go
  to the next stretch that has more to it than its hours.
- While others see the screen, the line is even and nothing is underlined. Another
  Mac's line is always even here, because it keeps this to itself.
- **A Mac's name stands before its line**, on its height, at the edge where all text begins.
  From there the line runs out of the page. So nothing crosses a name, and no name gives way
  to anything. The column for them is as wide as the longest name, but at most 24 % of the
  page and 160 px. What is longer is cut, and a pointer that rests on it shows it whole. One
  Mac has no name, and its line runs from edge to edge. Hours keep a margin.
- Where words have no room, a pointer that rests on the stretch shows them. On a ring it shows
  when Cortex spoke.
- **Paused:** the marker parts into two bars, as on a pause key. The first stands where the
  day was stopped, and its line ends there. The second stands where the pause is over, with
  its time in ink among the hours, and an hour that has no room beside that gives way. The
  hours are drawn as far as that, but never past the end of the day. Without an end on this
  day, and once the day was ended, the two stand close together. Nothing of it moves before
  the pause is over. Resuming closes them again. The mark of the app is parted whenever
  nothing is measured: while paused, once the day has ended, and while Cortex isn't running.
  A ring of that moment stands to the left of the bars: on them it would be a keyhole.
- **What was agreed and has not happened yet has the colour of the ruled line.** In the
  browser, which alone knows of it, that is the time for which somebody stays on one thing:
  a stroke from the marker on, and an upright line in ink with the time at its end. On the
  desktop it is the quiet hours of the week. The drawing repeats the sentence that says so
  ("Eleven sites wait until 16:20.") and never says anything that stands nowhere else.
- The page that comes instead of a site is the new tab with other things to press. The day
  is at the same place on both.
- Which sites wait is asked where it says how many, and changed by a press on one of them. One
  more is named right below: the field begins with the site on which somebody has opened the
  popup, because that is the one they mean.
- Four sizes: `page`, `window`, `popup`, `small`. A page of the browser that is 700 px wide
  or less draws its day as the window of the app does. In a `popup` no Mac has a name, and in
  `small`, one of many beside each other, only the lines remain. The list of days on the
  desktop has a row of its own between `window` and `small`: 61 px high, the lines of two
  Macs 20 px apart, the person's line 2.7 px. There a week stands apart from the one before.

## Motion

Things move along the lines or not at all.

- **Draw** (900 ms): the day's stroke draws itself, from where the day began to where it is
  now, once a day, on the first look. It goes at one pace, as its hours went, or most of it
  would be there before anybody could look. Each ring comes with it, and every word is there
  from the beginning. On the first run what is new at a stop draws itself the same way, and
  going back takes it away without a movement.
- **Settle** (240 ms): a stop on a suggestion fills when its change is really
  there, one after the other, and empties in the opposite order when it is taken
  back. The card itself comes in along a horizontal line, 24 px, and fades. A change
  that did not work has a stroke through its ring, and one of which nobody can tell a
  broken ring.
- **Leave** (140 ms): faster than arriving, and without a curve.
- Only position and opacity change. Nothing scales, bounces, blurs or loops. At
  rest every surface draws zero frames.
- With *Reduce Motion*, everything is simply there.

The breathing screen is one line that rises and falls, four seconds up and six down,
for five minutes; a dot runs along it, goes out at the right edge and comes in at the
left. Only the dot is redrawn. If the camera may look, the person's own breath is a
second, thin line through the same picture. The camera and the sound of the breath are
off until somebody switches them on, there.

## Words

Short, exact, present tense. Cortex talks about work and time, never about the
person's condition. It estimates focus and strain, and that decides *when* it says
something and *which* fact is worth a line. The facts are what it says.

| Say | Not |
| --- | --- |
| suggestion | intervention, nudge, prompt |
| Undo | restore workspace, revert |
| Pause, Resume | quiet mode, snooze, disable sensing |
| Stay on this | focus protection, distraction blocking |
| Browser and editor | extensions, bridge, connections |
| Claude | LLM backend, provider, planner |
| Your Macs | devices, peers, nodes |
| Diagnostics | advanced |
| "Working since 13:58." | "Focus state: FLOW" |
| "The same error for eight minutes." | "You seem overwhelmed." |
| hard going, about the work: "10:20 to 10:50 was hard going." | stressed, tense, strained |
| than you usually do | normal, average, baseline |
| "Cortex can't tell." | low confidence, no data |
| "Cortex isn't running on this Mac." | "Daemon offline" |
| "Cortex can't reach Mac Studio." | "Peer disconnected" |
| "Nothing changed. VS Code was closed." | "Operation failed" |

- What Cortex is not sure of it does not say, except to somebody who asks. That a day
  had no long piece in it is never said at all, and nothing is called divided.
- A long piece is about time and what was in front, never about a mind: no sentence
  says that somebody was focused.
- Numbers in sentences are spelled out ("one hour twenty"); in columns they are
  figures ("1 h 20").
- What ends is told by the clock: "until 11:47", not "for three more minutes". That is
  still true a minute later. With am and pm, twelve is "noon" or "midnight".
- An address or a file is always shown by its real name beside whatever the
  suggestion calls it: "Open re.match in the Python docs", *docs.python.org*.
- Say what will happen before the button, and what did happen after it. A button is deaf
  from the press on, and looks like it only after 400 ms: mostly it is done before.
  Whoever has pressed something waits for five seconds at most. Then the surface says that
  Cortex didn't answer and what is still so ("It is not paused."), and it can be pressed
  again.
- What has just come, has changed its words or has moved under the pointer cannot be pressed
  for 0.4 seconds. Nobody meant it yet. And a suggestion does not go from under whoever is on
  it, for a minute at most.
- The way out of a question is "Never mind", whatever was asked. "Got it" takes away what
  only had to be read.
- Whatever goes for good is *erased*, on every page. The question says in one sentence what goes and on
  which Macs, before anybody can answer, and one sentence says afterwards that it is gone. A day that
  was erased then looks like one on which nothing was kept, and not like an error.
- What Cortex cannot do yet it says where somebody would wait for it. As long as no browser and no
  editor was ever connected, Today says "No suggestions yet.", and beside it is what changes that.
- An error says what happened, what it means for the person's work, and what to
  press. No codes; those are in Diagnostics. While Cortex is not there, every place says
  why in the same words and offers the same help.

The daemon writes these sentences once, for all surfaces, in
[`cortex/services/presentation`](../cortex/services/presentation/). A surface
does not compose text about state.

## Layout of the desktop app

One window, three places: **Today**, **Days**, **Settings**. For Today it is 400 px wide
and as high as what it says: the upper edge stays, and the height changes only when
something comes or goes, at once. The other two have sizes of their own, and the way from
one place to another moves neither the corner of the window nor the names at its head.

The suggestion card and the breathing screen are separate because they stand over other
people's windows. Beside our own window the card keeps clear of it. A request to Claude
about the card has a window of its own, for as long as somebody reads it, and the card
steps aside until then. The first card of all says whose it is, in one line under the
buttons, and no other one does.

Escape closes what lies over a page: a question, a line somebody writes on, the card. It
never closes a window that has a title bar. The pointer stays an arrow, also over what can
be pressed.

Settings apply at once, all but "Size", which holds from the next start and says so. Each
group is one page, and its first line says how things stand ("Chrome and VS Code are
connected."), not what the page is called. The pages are listed at the left in the order in
which people look for them: General, Interruptions, Your Macs, Browser and editor, Focus and
strain, Camera, Claude, Privacy, Diagnostics.

While the camera is open, its page draws the face that it sees with a few lines, as in a mirror. That
is the one way to show somebody that it sees them, whether the light is right and how little is left
of a picture. It is drawn nowhere else, and only while nobody else can see the screen. Under it lies
today: three lines over the hours of the timetable, each around a thin one that is usual for this
person. Their scale is the same every day, so a quiet day looks quiet. No line has a colour, a zone or
a limit, because nobody can say from which pulse on something is the matter.

First run is a line with stops, one question on each: what it does, focus and strain,
browser and editor, Claude, another Mac. What Cortex can suggest nothing without comes before
what most do without. Every stop can be passed, and none of them asks macOS for a permission.
Closing the window leads to Today. Whoever had Cortex before is asked only what is new, and
reads what has gone. The camera is asked for where it is of use, on the breathing screen or
beside its switch, and nowhere else.

Whoever has switched that on is asked now and then how the last half hour was. A small window comes
in where a suggestion does, when their hands rest. It has three words to press, *Easy*, *As usual* and
*Hard going*, goes by itself after three quarters of a minute, and nothing is missing if nobody
answers. Whoever lets three pass is asked once a day from then on.

Under all five stops lies the same example of a day, from edge to edge and at the same place.
Each stop adds the one sign that it is about, with a few words beside it that go at the next
one: where somebody was and was not, how the time went, where Cortex spoke and why, what it had
to offer, and the way over to another Mac. Nothing is there that their own day will not have. So at the end
somebody can read it, and nobody has read a legend. Here one Mac alone has its name, too. The
picture is there whole or not at all: where a stop needs the room, and in a small window, it is
left out, and the buttons keep their place. The last button leads to the day, "Show my day", and
beside it is the longer way, "Link another Mac".

## The website

[`site/`](../site) is one page, and the page is one day: the Macs' lines run from
top to bottom, scrolling is time passing, and the highlighter stays at now, until the
lines end and it with them. It is built from the app's own tokens, type, documents and
drawings (`make site`).

A drawing that is only made smaller takes its letters with it. So every line on the page
is drawn for pages of several widths, and each page shows the one that fits: a phone has
the whole day, in letters that can be read, and nothing has to be pushed aside to be seen.
Where the time does not fit, as in the recording, a narrow page leaves out the beginning,
which its words have told, and never the end, which it is about.

## Pictures of the protocol

Letters between machines are drawn by the same rules: time runs across, a machine is
a line with its name before it, a letter leans, a thick stroke is what the picture is
about, and the one highlight is where a mistake shows. They are recordings of the code
(`python -m cortex.scripts.pictures`).

## Checked automatically

- Contrast of every pair of roles in every palette (text 4.5:1, lines that carry
  meaning 3:1).
- At most one highlight and one main button per view, in every state of the gallery.
- Nothing clipped, in every state, with long and with Chinese text.
- Every button is pressed in every place, and what comes of it stands in a table
  ([`test_every_press.py`](../cortex/tests/unit/desktop/test_every_press.py)).
- No frames, no paints and at most one timer a minute at rest.
- Colours, sizes and durations only from the tokens.
