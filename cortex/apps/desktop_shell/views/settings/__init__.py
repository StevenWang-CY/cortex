"""Settings: a list of places, and one page for each.

==========================  ===================================================================
:mod:`~.page`               The frame: which places there are, and the page beside the list.
:mod:`~.leaf`               What every page is made of: a first line, sections and rows.
:mod:`~.seen`               Whether anybody can see a page.
:mod:`~.store`              What was chosen, what waits for an answer, what was refused. No Qt.
:mod:`~.chosen`             What there is to choose, and how it is noted between two starts. No Qt.
:mod:`~.older`              What a window up to 0.6 has kept by itself. No Qt.
:mod:`~.kept`               Where this app keeps its notes on a Mac.
:mod:`~.general`            When Cortex starts, new tabs, and when a day is over.
:mod:`~.programs`           Which browsers and editors talk to Cortex.
:mod:`~.focus`              How undivided the time is, from what Cortex tells that, and what it knows.
:mod:`~.focus_rows`         Who is silent, that it is hard going, and whether the camera may look.
:mod:`~.claude`             Whether it writes, through whom, with which key, and for how much.
:mod:`~.privacy`            Whether anything leaves this Mac, and what is kept on it.
:mod:`~.interruptions`      How often Cortex speaks, when it never does, and about what.
:mod:`~.speaking`           The same in words. No Qt.
:mod:`~.silence`            About what it is silent for a while, and how it speaks again.
:mod:`~.quiet_hours`        A week that can be drawn on, by hand and by the keyboard.
:mod:`~.week_lines`         Its picture.
:mod:`~.hour`               Each of its hours, for those who listen.
:mod:`~.week`               The quiet hours themselves, and in words. No Qt.
:mod:`~.macs`               Which Macs are linked, and what was pressed about them.
:mod:`~.mac_row`            One of them.
:mod:`~.beginning`          How one more comes in: buttons and forms.
:mod:`~.macs_parts`         A trouble, a code, what they share, a last question.
:mod:`~.macs_sight`         What stands there for one document. No Qt.
:mod:`~.macs_model`         What becomes of what was begun or pressed. No Qt.
:mod:`~.linking`            What is pressed there, and how to read what is typed. No Qt.
:mod:`~.diagnostics`        Whether everything works, and what is asked for to know it.
:mod:`~.diagnostics_parts`  What Cortex needs, what happened, a report.
:mod:`~.look_now`           A minute with the camera.
:mod:`~.look`               What it told, in words. No Qt.
:mod:`~.health`             The answer to "does it work?", and the report. No Qt.
==========================  ===================================================================

Every page is a :class:`~.leaf.Leaf`. A setting is a row of :mod:`~.leaf` that is given the
store and the name of the setting; it shows what holds, changes it at once, and says why if
it did not hold. Whatever else a page shows comes to it as a document, through a method
``apply_...``, and whatever else is pressed on it leaves as a signal.
"""
