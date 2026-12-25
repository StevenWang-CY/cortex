# Setting up Cortex

## What you need

A Mac with macOS 14 or later, and Chrome, Edge, VS Code, Cursor or VSCodium. Without one of
those your day still draws itself, but there is nothing that Cortex could suggest.

You need no account. A key for Claude and the link to another Mac can come later, or never.

## Installing it

Take the disk image for your Mac from the
[releases](https://github.com/StevenWang-CY/cortex/releases/latest): `arm64` for Apple
silicon, `x86_64` for Intel. Open it, drag Cortex into Applications, and open it there. From
any other folder nothing can connect to it.

The first time, Cortex shows five steps: what it does, whether it may estimate how long you
stay with one thing, your browser or editor, a key for Claude, and another Mac. Each can be
passed, and all of it is in Settings later. Without a browser or an editor Cortex draws your
day, and all it offers is a break.

Closing the window does not stop Cortex. It stays in the menu bar, and *Quit Cortex* is there.

## What macOS asks for

For what it does all day, Cortex needs no permission, and you will not find it under
Accessibility, Input Monitoring or Screen Recording, unless [a version up to 0.6](#updating-it) has
left its name there. macOS can ask you something in these cases:

| When | What it asks | If you say no |
| --- | --- | --- |
| You press *Look for a minute* in Settings, *Camera*, or switch on *Look while I work* or *Check that you’re there* on the same page, or *With the camera* on the breathing screen | whether Cortex may use the camera | Everything else works. |
| You switch on *Open at login* | whether Cortex may do that. The page then has a button that leads to System Settings. | You open Cortex yourself. |
| Your Keychain is locked, and a key for Claude or for your other Macs is in it | your password | Cortex writes its suggestions itself, and this Mac stays apart from the others. |
| The relay for your other Macs is in your own network, from macOS 15 on | whether Cortex may find devices there. This was not tried yet. | The Macs do not find each other. |

## Connecting a browser

In Settings, *Browser and editor*, press *Connect* beside Chrome or Edge. Cortex tells the
browser where to find it, opens the browser's page about extensions, and puts the place of its
own extension onto the clipboard. The rest only you can do. Settings lists the same steps and
goes on with you:

1. Switch on *Developer mode*, at the top right in Chrome and at the left in Edge.
2. Press *Load unpacked*.
3. Press Shift-Command-G, then Command-V, then Return twice.
4. Quit the browser with Command-Q, and open it again. To close its windows is not enough.

*Connected.* appears as soon as the extension talks to Cortex. The browser wants all this
because no store has the extension yet, so it comes out of a folder in the app.

In a browser that is connected, a new tab shows your day. If you would rather have your old
one, switch off *Your day on new tabs* in Settings, *General*.

Once you have set a goal, *Stay on this* is under the mark in the toolbar. For as long as you say,
eleven sites, YouTube and Reddit among them, and any that you add show first until when you wanted
to stay. You can go on to them, and let all of them through at any time.

## Connecting an editor

Press *Connect* beside VS Code, VS Code Insiders, Cursor or VSCodium. That is all. If the
editor was open, press Shift-Command-P in it and choose *Reload Window*.

## Claude, if you want it

Cortex writes its suggestions by itself. With a key of yours, Claude can write better ones.
All of it is in Settings, *Claude*:

- **The key** comes from Anthropic (in the Claude Console, for a single workspace) or from
  Amazon Bedrock, where you also say in which region you have made it. Google needs none: there
  Cortex uses the sign-in of Google's command line, `gcloud auth application-default login`. A key
  stays in the Keychain of this Mac. One from Anthropic is tried once, and nothing but the key goes
  along.
- **What goes.** Claude is asked about an error that stays and about a hard problem. What Cortex
  noticed of them goes. The lines around an error go along if you switch on *The code in sight*.
- **How it is asked.** At first nothing goes that you have not read: press *Ask Claude* on the
  card, look at every word, and press *Send it once*. If you would rather have what Claude writes at
  once, press *Read an example* and then *Go ahead*. From then on Cortex asks by itself, until you
  press *Show me again*. [Privacy](privacy.md#to-claude) says what it holds back all the same, and
  *What went in the last seven days* has every word.
- **What it costs.** *Limit* is what may be spent in any 24 hours, $1.50 unless you choose
  another. When it is reached, Cortex writes by itself again.

## Focus and strain

Cortex estimates how long you stay with one thing. It goes by the program and the page in front and by
whether anything happens at the keyboard, and never by what you type. The line of your day is heavier
there, and a suggestion waits for a moment when you have saved or your hands rest. All of it is
in Settings, *Focus and strain*:

- *Estimate focus and strain* can be switched off.
- *How was the last half hour?* is for you to say: *Easy*, *As usual* or *Hard going*. After the last one
  Cortex helps sooner for two hours, and offers a break earlier.
- *Ask me how it was* is off until you switch it on, for each Mac by itself. Then a small window asks
  the same at most five times a day, when your hands rest and never about a film, and goes by itself.
  After twenty answers Cortex begins to guess what you would say. It keeps that to itself until it is
  right more often than a simple rule. For most people that never happens, and the page says how it
  stands.

If it was different from how Cortex took it, press that stretch on the line, on *Today* or on a day under
*Days*, and say so: *It wasn’t*, *It was hard going*, *It was easy*. Cortex goes by your word, and *Undo*
takes it back.

What the estimate cannot tell is in [What Cortex cannot do](limitations.md#focus-strain-and-the-camera).

## The camera

It is closed until you want something of it, and all of that is in Settings, *Camera*:

- *Look while I work* keeps it open while you are at this Mac. Cortex then knows reading from an empty
  chair, and somebody at their screen from somebody at their phone. It learns where your screens are
  from which way you look while you type or point, so for the first twenty minutes it only says that
  you are here, and on battery for the first hours. Beside the lines of your face the page has your
  pulse and your breathing of this moment, and below it today, around what is usual for you. Its light
  is on all that time. On battery it opens for one minute in five. After five minutes with your phone
  it closes, until you touch this Mac again.
- *Check that you’re there* is the small way: two or three seconds, at most twice an hour, when your
  hands are still.
- *Look for a minute* says once what can be read of you.

Sit so that your face is in the light, about as far away as you type. If the page says *The camera
doesn’t see you*, look which one it uses: with more than one there is a row to choose.

## Another Mac

Link two Macs, and a pause on one holds on both, your day is one line, and what you left on
the one is offered on the other, once you switch that on. Between them you need a relay: a small
program that is always there, passes sealed letters on, and can read none of them. It runs on a
machine of yours that stays awake, or at Cloudflare, which costs nothing for one person. To set it
up takes a terminal, and [its guide](../relay/README.md) goes through it.

1. On one Mac, in Settings, *Your Macs*, press *Link another Mac*. Enter the address of the
   relay and its door key, and press *Show a code*.
2. On the other Mac, at the same place, press *Enter a code*, type both lines, and press
   *Link this Mac*. The code works once, for ten minutes.
3. The first Mac says who is at the door. Press *Let it in*.

Pauses and quiet hours always hold on all of them. Your day, your goals, and your open tabs and
file have a switch each, and the last one is off until you want it. The limits count for all Macs
together, and Cortex speaks only on the one you are at. While the relay cannot be reached it says
nothing, unless you allow that on the same page.

*Unlink* takes a Mac out, even while it is away. It gets nothing new from then on, and keeps
what it has. If a Mac was lost or sold, unlink it on another one, and then give the relay a
[new door key](../relay/README.md#the-door-key). *Stop linking this Mac* does the same from
its own side.

## Updating it

Cortex does not look for new versions by itself. If there is one, quit Cortex and put the new one
in the place of the old one in Applications. Your days, goals and settings stay. The extension
in the browser renews itself. An editor keeps the one it has: Settings, *Browser and editor*, says
which of them needs the new one, and *Update* beside it puts it in.

Whoever comes from a version up to 0.6 reads once, in the first window, what is new and what has gone.
Those versions asked macOS for Accessibility, Input Monitoring and notifications. Cortex needs none
of them any more, and you can take it out of these lists in System Settings.

If you go back to an older Cortex, it may say that your days are from a newer one. It then changes
nothing in them, and does not start.

## Removing it

While Cortex still runs:

1. In Settings, *Your Macs*, press *Stop linking this Mac*, if it was linked.
2. In *Claude*, remove the key.
3. In *Privacy*, press *Erase everything*. That also reaches the browsers and editors that are
   connected.
4. In *General*, switch off *Open at login*.

Then remove the extension in your browser (`chrome://extensions` or `edge://extensions`) and in
your editor, quit Cortex, and put it into the Trash. What is left are settings and logs. In the
Finder, Shift-Command-G leads to each of these places:

| Place | What is there |
| --- | --- |
| `~/Library/Application Support/Cortex` | what Cortex has kept, copies of it, and the key for browser and editor |
| `~/Library/Logs/Cortex` | what it has written about itself |
| `~/Library/Preferences/com.cortex.Desktop.plist` | your settings, and where its window was |
| `~/Library/Application Support/Google/Chrome/NativeMessagingHosts/com.cortex.launcher.json` | where Chrome finds Cortex |
| `~/Library/Application Support/Microsoft Edge/NativeMessagingHosts/com.cortex.launcher.json` | where Edge finds it |

macOS may keep something of its own about every app that has run. For Cortex that is called
`com.cortex.daemon`, in `~/Library/Caches`, `~/Library/HTTPStorages` and
`~/Library/Saved Application State`. A report of a crash is in `~/Library/Logs/DiagnosticReports`.

If you could not do the first two steps, look for `cortex` in the app Keychain Access and
delete what you find. A relay goes on until you stop it.

## When something does not work

What usually helps, in the order in which to try it:

1. Look into Settings, *Diagnostics*. Its first line says what is wrong, if Cortex knows it.
2. If it is about a browser, quit that with Command-Q and open it again.
3. Quit Cortex in the menu bar, and open it again.

| You see | What to do |
| --- | --- |
| *Connected.* does not come. | Quit the browser with Command-Q, not only its windows. If that does not help, remove Cortex on the browser's page about extensions, and connect it anew. |
| "The extension is there, but Chrome can’t find Cortex." | Press *Connect again*, and then quit the browser. |
| "Cortex and this extension don’t fit together." | One of them is older. Quit the browser and open it again; connect the editor again in Settings. If that does not help, get the latest Cortex. |
| "Cortex didn’t let this editor in." | Quit Cortex and open it again. It then leaves a new key for the editor. |
| "Nothing can find Cortex here." | It is not in the folder Applications. Quit it, move it there, and open it from there. |
| "Cortex didn’t start." | If another program uses port 9472 or 9473, the line below says so. End that program, and try again. If it says which setting it can’t read, that is a line in a file of [yours](settings.md). Otherwise the log has what happened. |
| "Cortex is already running." | The line below says why that one does not come to the front. If another account of this Mac has it open, quit it there. Otherwise press *Quit the other one*: this one begins as soon as that has put everything away. |
| "An older Cortex is still running." | It was open when you put the new one into Applications. *Quit the other one* ends it, and nothing of your day is lost. |
| "Your days are from a newer Cortex." | This one is older than the one you had before. Get the newest. Nothing you had was changed. |
| "Cortex can’t read what it has kept." | The file is damaged, and Cortex has changed nothing in it. *Start with an empty one* puts it aside before, and deletes nothing. |
| "macOS doesn’t let Cortex use the camera." | *Open System Settings* beside it leads to the switch. |
| Cortex never says anything. | If Today says "No suggestions yet.", connect a browser or an editor: without one of them all it offers is a break. Otherwise there is often nothing to say: there are [four reasons](limitations.md#what-it-notices-and-what-it-misses), at most two suggestions an hour, and each waits for a good moment. A reason that you have let pass three times in a row falls silent for two days, and then for longer. If Diagnostics says "Everything works.", look into *Interruptions*: it says what is silent, and *Speak again* ends that. |
| It says too much. | In *Interruptions* you choose how often, when, and about what. |
| "The relay wants another door key." | Somebody has changed it. Enter the new one on each of your Macs. |
| "This Mac and the relay disagree about the time." | *Open Date & Time* beside it leads to the clock. |
| "This Mac is a copy." | It was set up from another one, by Migration Assistant or a backup. Press *Link this Mac again*. |

If none of it helps, [Support](../SUPPORT.md) says what to send.
