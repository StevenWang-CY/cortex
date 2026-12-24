# Cortex for VS Code

Your day beside your code. This is the editor's side of
[Cortex](https://github.com/StevenWang-CY/cortex), an app for the Mac, and it does nothing
without it.

The panel shows what the app shows: your goal, the day as a line, and what you can pick up
again. If you have worked beside the same error for eight minutes, Cortex may offer one step.
When you agree, this extension shows the file at its line, and for five minutes *Undo* leads
you back. It never changes a file.

## What it tells Cortex

The app runs on this Mac, and nothing else is spoken to. It learns which file is in front, the
lines in sight, the function you are in, and the problems that VS Code lists. It also sees the
code in sight, unless you switch off *Share Editor Content*. Of a file that Git ignores it
learns the path and the lines only, and during a pause nothing at all.

What becomes of it is written down in
[Privacy](https://github.com/StevenWang-CY/cortex/blob/main/docs/privacy.md).

## Connecting it

Open Cortex, then Settings, *Browser and editor*, and press *Connect* beside your editor.
