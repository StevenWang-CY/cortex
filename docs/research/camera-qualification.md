# What the camera can read

How well Cortex reads a pulse, a breath and closed eyes from the camera, and how we know. When it
opens is decided in [ADR 0015](../adr/0015-the-camera-looks-when-there-is-a-reason.md) and [ADR
0016](../adr/0016-an-open-camera-for-whoever-wants-one.md). All of this comes from recordings. Nobody
has tried a live camera yet.

## How well it reads

Forty people sit still before a webcam for three minutes, ten of them once more after some
squats. A sensor on the finger says what is true. *Read* is how often there was a value, *right*
how many of the values were within five beats or two breaths a minute.

| | Looks | Read | Right |
| --- | ---: | ---: | ---: |
| Pulse, from a minute | 453 | 95 % | 98 % |
| Pulse, from forty seconds | 513 | 93 % | 99 % |
| Pulse before and after, as the breathing screen tells it | 70 | 97 % | 96 % |
| Breathing, from a minute | 345 | 34 % | 97 % |
| The line of the breath, for a whole minute | 345 | 37 % | 93 % |

Another 147 looks of a minute were left out, because the sensor gave no rate that its own signs
agree on. These forty were easy: of the 116 people with whom the code was made it reads 85 looks
in 100, and 99 in 100 rightly. That somebody is there was seen in each of 960 pictures, and in
none once the head was covered.

Instead of a number there may be "too dark", "you moved", "too short", "no face", "no shoulders"
or "not sure": also when a head nods in time, when two faces are about the same size, when the
wall beats as well, and below nine breaths a minute.

What the table does not say:

- **No pulse to be seen.** One look in seventy at such a face gives a number all the same.
- **Slow hearts.** Nobody in the set was below 49. Of slower ones that were made up, three in ten
  are read at 45 and hardly any below 43, one in a hundred as its double.
- **Other cameras.** One webcam filmed them all, and only for it is known how far the doubt can
  be trusted. Of ten people whom two others filmed as well, 39 and 25 looks in 100 were read.
- **People who move.** At the wheel of a
  [driving simulator](https://doi.org/10.5281/zenodo.16414188) 64 people were read in 9 looks of
  100, 98 in 100 rightly, with the strict limit for heads that move; with the one for still heads
  it is about 20 and 91. Somebody at work will be between the wheel and the table.

## Over five minutes

While the camera is open at work the last minute is read every ten seconds, and five minutes get
one rate from all these readings, the unsure ones as well. *Read* and *right* mean the same as above.

| | People | A minute: read | right | Five minutes: read | right | off by more than ten |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Students](https://doi.org/10.17632/bx8982xgwt.1) who sit still | 24 | 58 % | 98 % | 83 % | 99 % | none |
| [At a game](https://osf.io/qrkcf/), before a webcam | 8 | 54 % | 99 % | 88 % | 22 of 22 | none |
| [At the wheel of a simulator](https://zenodo.org/records/16414189) | 42 | 21 % | 86 % | 29 % | 96 % | 1 % |

Four of the eight players move so much that hardly a minute of them is told. Over five minutes three
of the four are read. The middle of the sure readings alone was right in 90 of 100 for the students
and 70 for the drivers. Of 234 five minutes from which
the pulse had been taken out, one got a rate.

On the battery the camera is open for one minute in five. In one case of eight that minute is more
than five beats away from its five, however well it is read.

What nobody knows:

- Whether it is right for players who move. The wrist band told the truth over five minutes for only
  three people, one of whom moved.
- What a rise means. In one quarter of an hour of twenty, hearts at a computer beat ten faster than
  usual, and nobody noted why.
- A live camera, dark skin, a whole day.
- What a light does that goes up and down at the pace of a heart. Of 24 minutes that were made up, with
  such a rhythm on the wall as well, all were noticed if it was as strong as a pulse, and 15 if it was
  half as strong. What is not noticed is told as a pulse.

## Closed eyes

While the camera is open at work, the points of a face say for how much of the time its lids are down.
Closed is less than half of the person's own open eye of the last five minutes.

| | People | |
| --- | ---: | ---: |
| [Marked](https://www.blinkingmatters.com/research) as fully closed, and called closed | 4 | 92 % |
| Outside any blink, and called closed | 4 | 1.2 % |
| Time with closed eyes, marked and told | 4 | 2.7 and 3.1 % |
| Closed for longer in their [drowsy](https://sites.google.com/view/utarldd/home) video than in the alert one | 23 | 21 |
| Of these, eight who were looked at once, at the end | 8 | 8 |

Both sets were only tested on. No number in the code comes from them, though the mistakes in the first
led to one of the rules. What tells a closed eye from one that looks down or squints was settled on
points of 34 people of MCD-rPPG, with lids moved by hand. The program that moved them is not in this
repository.

Nothing is made of less than **five points** above the usual. Nine of the 23 drowsy videos go so far, and 8
in 100 alert people who sit down anew (2 to 22). So it is a number beside the usual one, and says
nothing about being tired.

What nobody knows:

- People at work. All of these watch, read or sit still.
- One person on two days.
- Glasses. In the one marked video with them the time was two points too long.

## How it was checked

The videos are those of [MCD-rPPG](https://huggingface.co/datasets/kyegorov/mcd_rppg), which may
be passed on under CC BY 4.0. With 36 people the numbers in the code were chosen, on 80 more it
was tried and mended. The forty who judge were drawn by lot from the other 484, and looked at
when nothing changed any more. Only the line was mended once after that, for whoever sits back in
the first seconds. The code gets 640 x 480 pictures, fifteen a second, as from a camera.

```bash
uv run --project cortex --with av python -m cortex.scripts.qualify_camera --files > files.txt
mkdir -p videos && cd videos && xargs -I{} curl -fL --create-dirs -o {} \
  https://huggingface.co/datasets/kyegorov/mcd_rppg/resolve/main/{} < ../files.txt && cd ..
uv run --project cortex --with av python -m cortex.scripts.qualify_camera videos
```

That fetches 2.6 GB, prints the table, and ends with 1 if fewer than 80 of 100 looks of a minute
are read, or fewer than 97 of 100 rates or 90 of 100 breaths are right.

## Darker skin

Three people of [another set](https://doi.org/10.4121/uuid:2ac74fbd-2276-44ad-aff1-2f68972b7b51)
sat still in light from 35 to 2720 lux. Those videos are for research only: nothing made from them
may be passed on, and nothing of them is in the code or its tests.

With light skin 46 looks in 100 were read, with intermediate skin 39, with dark skin none, and 94
in 100 rightly. The coder of these files beats in them, on the wall as well. With its rhythm taken
out by hand 98, 96 and 60 are read. Nobody knows to which of the two a live camera comes nearer.
At 5 lux an earlier version gave 15 numbers in 100 looks, and none was right.

## What nobody has tried

- A live camera: its pace, its own rhythm, how long its light takes to be right.
- People at work: typing hands, two displays, glasses with reflections, a lamp or a window behind
  them. More than one person with dark skin.
- Slow breathing. With six breaths a minute a heart may swing by ten beats and more, and Cortex
  turns that back. In hearts made up to swing by fifteen, 95 to 100 values in 100 were right.
- Somebody who does not breathe. A breath that is held ends the line after eight seconds, but a
  picture that sways a little from the beginning looks like shallow breathing.

## What was tried and left out

| | Why |
| --- | --- |
| Variability of the pulse | 17 ms wrong for a minute; people at rest differ by about 20 |
| Counting blinks | the count of one minute is 3.4 away from that of three, and it adds nothing to how long the eyes are closed |
| Thirty pictures a second | reads 90 looks in 100, not 86, at a price nobody knows |
| One mean colour of the face, not 58 patches | reads 82 |
| Another projection (CHROM), not POS | reads 72 |

## What it costs

On an Apple M4 with little else to do, with pictures from a file, a look takes 45 mW and a breath
to follow 70, both under 5 % of one core; with much to do up to 70 and 95. A glance whether
somebody is there takes 0.04 J, the first after a start 0.5 to 0.7, and about 40 MB stay in memory.
What the camera draws comes on top, and nobody has measured it. If it is 3 W, ten looks and ten
glances a day take one per cent of a laptop's battery at most, and every five minutes of
breathing half a per cent more.

Open all the while somebody works, it takes 35 to 75 mW for the pictures and less than 8 % of one
core. On battery it is open for one minute in five. With 3 W for the camera a working day of eight
hours then takes 5 Wh, which is a tenth of a small laptop's battery.

## Ten minutes with your own Mac

```bash
uv run --project cortex python -m cortex.scripts.qualify_camera --live    # ten looks
uv run --project cortex python -m cortex.scripts.qualify_camera --power   # what it draws
```

Both open the camera, and ask before. For the first put on a pulse oximeter or a watch; the second
needs half an hour on the battery. Then try a muted call, a lid that closes in the middle of a
look, a camera that is unplugged, a phone that wakes up nearby, and a look with every window of
Cortex closed.
