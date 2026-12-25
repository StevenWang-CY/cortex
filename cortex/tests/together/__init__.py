"""One person at one Mac, with everything of Cortex on it at once.

The app with its windows and its daemon is in this process and draws off the screen. A real Chromium
with the extension and an editor with its own are programs beside it, and all of them are really
connected. Only three things are played: the Mac under them, the hands, and the time.

What these tests are for lies between the parts: that every surface says the same, in the same words
and at the same time. Each part has tests of its own.

    make together                       builds what they need, and runs them
    TABLE=folder make together          and writes down there what each surface has said

They need Node, and Playwright's Chromium.
"""
