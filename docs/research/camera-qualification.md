# What the camera can read

How well Cortex reads a pulse and a breath from the camera, and how we know. When the camera
opens is decided in [ADR 0015](../adr/0015-the-camera-looks-when-there-is-a-reason.md); the
code is `cortex/services/camera/`. All of this comes from recordings. Nobody has tried it on a
live camera yet.

## How well it reads

Forty people sit before a webcam for three minutes, ten of them once more after some squats. A
sensor on the finger says what is true. *Read* is how often there was a value, *right* how many
of the values were within five beats or two breaths a minute.

| | Looks | Read | Right |
| --- | ---: | ---: | ---: |
| Pulse, from a minute | 441 | 84 % | 99 % |
| Pulse, from forty seconds | 496 | 81 % | 98 % |
| Pulse before and after, as the breathing screen tells it | 68 | 91 % | 98 % |
| Breathing, from a minute | 454 | 28 % | 98 % |
| The line of the breath, there for a whole minute | 454 | 21 % | 86 % |

The rates are 1.0 a minute wrong on average, and the worst by 8. In 3 of the 50 recordings no
pulse was ever read. Another 159 looks of a minute were left out because the sensor gave no rate
that its own signs agree on; in 147 of them Cortex would have told one, and nobody knows how
often rightly. Whether somebody is there was tried on 828 single pictures: a face was found in
all of them, and in none once the head was covered.

These people had been asked to sit still. Of 70 others at the wheel of a
[driving simulator](https://doi.org/10.5281/zenodo.16414188) 9 looks in 100 could be read, 98 in
100 of them rightly. Somebody at work will be somewhere between the two.

**Where it says nothing.** Instead of a number there is "too dark", "you moved", "too short",
"no face", "no shoulders" or "not sure": also when a head nods in time, when two faces are about
the same size, when the rate is seen on the wall as well or is as even as a machine, and when
somebody breathes less than nine times a minute. A pulse before and after needs two readings
from different seconds that agree, and a third of all readings sure.

## How it was checked

The videos are those of [MCD-rPPG](https://huggingface.co/datasets/kyegorov/mcd_rppg), which may
be passed on under CC BY 4.0. With 36 of its people the numbers in the code were chosen. The
forty who judge were picked by their place in the list, and nobody had looked at them before.
The code sees them as it would see a camera: 640 x 480, fifteen pictures a second, nothing taken
out.

The pulse was judged once. The look at the wall was added later, and the figures stayed the
same. Breathing failed at first: 73 of 100 values were right, against 96 for the 36. The fault
lay in the reference. Blood vessels have slow waves of their own, and two of the three signs of
breath in the finger agreed about those. Half a minute of ECG sided with the chest for four of
the nine people in doubt, with the finger for one, with neither for four. Now the signs are read
by how fast they move and not how far, which makes all three agree more often, and so is the
chest. That was decided on the 36, but the forty had been seen by then.

```bash
uv run --project cortex --with av python -m cortex.scripts.qualify_camera --files > files.txt
mkdir -p videos && cd videos && xargs -I{} curl -fL --create-dirs -o {} \
  https://huggingface.co/datasets/kyegorov/mcd_rppg/resolve/main/{} < ../files.txt && cd ..
uv run --project cortex --with av python -m cortex.scripts.qualify_camera videos
```

That fetches 2.2 GB, prints the table and ends with 1 if fewer than 80 of 100 looks of a minute
are read, fewer than 97 of 100 of these are right, or fewer than 90 of 100 for breathing.

## Darker skin

Three people of [another set](https://doi.org/10.4121/uuid:2ac74fbd-2276-44ad-aff1-2f68972b7b51)
sat still in light from 35 to 2720 lux, one with light, one with intermediate and one with dark
skin. Those videos are for research only. Neither they nor anything made from them may be passed
on, and nothing of them is in the code, in the tests or in the marks above.

Of the first person 46 looks in 100 were read, of the second 39, of the third none, and 94 in 100
rightly. These files were coded twice, and the coder beats in them 50, 125 and 150 times a
minute. Cortex finds that on the wall beside the head as well, and says nothing. With the rhythm
taken out by hand it reads 98, 96 and 60, and 98 in 100 rightly. A live camera has no coder, but
nobody knows to which of the two it comes nearer.

## What nobody has tried

- A live camera: whether it has a rhythm of its own, and how long the light takes to be right.
- People at work: typing hands, two displays, glasses with reflections, a lamp or a window
  behind them. More than one person with dark skin.
- Slow breathing. With six breaths a minute a heart may swing by ten beats and more. Such hearts
  were made up and put into the noise of the 36 faces: 93 to 100 values in 100 were right, against
  1 before the reading knew about it.

## What was tried and left out

| | Why |
| --- | --- |
| Variability of the pulse | 17 ms wrong for a minute; people at rest differ by about 20 |
| Blinks | the count of one minute is 3.4 away from that of three |
| Thirty pictures a second | reads 91 looks in 100 instead of 87; nobody knows what the camera takes for it |
| One mean colour of the face instead of 58 patches | reads 81 in 100 instead of 86 |
| Another projection (CHROM) instead of POS | reads 73 in 100 |
| Threads of the lowest class | on a busy Mac the whole program stood still for up to 9.8 s |

## What it costs

On an Apple M4, with pictures from a file at their own pace and no camera, a look takes 42 mW and
4.5 % of one core, following a breath 52 mW and 4.8 %, and a glance whether somebody is there
0.04 J. The first one after a start takes 0.6 J, and 50 MB of memory that stay. What the camera
draws comes on top, and nobody has measured it. If it is 3 W, ten looks and ten glances a day
take about one per cent of a laptop's battery.

## Ten minutes with your own Mac

```bash
uv run --project cortex python -m cortex.scripts.qualify_camera --live    # ten looks
uv run --project cortex python -m cortex.scripts.qualify_camera --power   # what it draws
```

Both say that they open the camera, and wait for a "yes". For the first put on a pulse oximeter
or a watch. The second needs a Mac on its battery. Worth a look beside them: a call that is
muted, the lid closed in the middle of a look, a camera that is unplugged, a phone that wakes up
nearby, and a look with every window of Cortex closed.
