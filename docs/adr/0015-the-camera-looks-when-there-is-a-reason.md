# ADR 0015: The camera looks when there is a reason, and through macOS itself

- Status: Accepted
- Date: 2026-12-24
- Supersedes: [ADR 0008](0008-qualified-camera-physiology.md), together with
  [ADR 0013](0013-focus-and-strain.md)

## Context

The camera was open for as long as Cortex ran. It read a pulse, the pulse's variability,
breathing, blinking and the head, thirty times a second, on half a core, at the price of about
a third of a laptop's battery in a working day, and with the green light on all the time.

We measured what of this is true, on recordings of people who sat still, with a reference
sensor, and what it is worth.

- **A pulse can be read, by looking for a minute.** Read as described in the
  [qualification](../research/camera-qualification.md), a look of sixty seconds gave a rate
  in 95 of 100 cases for forty people whom nobody had looked at before, and 98 of 100 of
  these were within five beats. For the 116 people with whom it was made it was 85 and 99.
  The reading before gave one in half of the seconds of the person it had been tried on, and
  none at all for two people with darker skin. Of them the new one reads 39 and 0 of 100
  looks as those files are, and 96 and 60 once the rhythm of their coder is taken out by
  hand, more than nine in ten of them rightly. For somebody who moves about it is far less.
- **Its variability cannot.** It is off by as much as people differ.
- **Breathing can be read from the chest**, and is right in 97 of 100 of the minutes in which
  the reading is sure. That is one minute in three.
- **None of it says how strained somebody is.** Four data sets with sensors on the body found
  nothing that could be used at a desk (ADR 0013). To open a camera for it would be to collect
  something that nobody can use.
- **The library that found the face reports to its maker.** MediaPipe 0.10.35, which
  Cortex used, sends figures about its use to Google, and the package offers no switch for it.
  No picture leaves the Mac, but "nothing leaves the Mac" was not true.

## Decision

1. **The camera opens for three reasons, and each is started or switched on by the person
   where it is of use to them.** There is no general switch "camera" and no question about it
   in the first run.
   - *Breathing.* For the five minutes of the breathing screen it shows their own breath as a
     second line beside the one to follow, and their pulse at the beginning and at the end.
   - *Is somebody there?* If the hands have been still for a while, only a look can tell
     reading from an empty chair. It takes two or three seconds, at most twice an hour, and
     only where it changes something: the time counts as undivided, or a suggestion waits until
     they are back.
   - *Look now*, in Diagnostics: a minute, and what can be read from it, with its doubt.
2. **Never by the clock.** What no part of Cortex uses is not collected.
3. **Never** while Cortex is paused, the screen is locked or the lid is closed, during a call,
   while another program uses the camera, or on a battery that is nearly empty. An iPhone is
   never taken for a camera.
4. **Through macOS itself.** AVFoundation delivers the frames and Vision finds the face.
   MediaPipe and OpenCV leave the app.
5. **A value comes with its doubt or not at all**, and a reading that is not sure is left out.
6. **No picture is written or sent**, and each is gone within two seconds, on a busy Mac within
   five. The points of the face go after four. What is left of a frame is the mean colour of 58
   patches of skin and twelve beside the head, where the head was and how wide, and how far the
   chest has moved. What is left after the look are two numbers.

## Consequences

- A working day costs about one per cent of a laptop's battery at the most, instead of a
  third, and half a per cent more for each five minutes on the breathing screen. Nobody has
  measured the share of the camera itself; the one per cent holds even if it took four times
  as much as we think.
- The app is 171 MB smaller.
- The green light comes on when somebody has just asked for it, or for two or three seconds
  when they have switched that on.
- No live camera has been tried yet. Dark skin rests on one person. Whoever it cannot read is
  told so, and loses a line in the breathing screen and nothing else.
