"""Claude, as something that can be asked, before anybody has thought about what to ask.

===================  ==============================================================
:mod:`~.models`      Which models there are, and what each of them costs.
:mod:`~.providers`   Through whom they can be asked. The one table that knows them.
:mod:`~.keys`        What a key looks like, and where the one of this Mac is found.
:mod:`~.google`      The sign-in that Google's own programs keep on this Mac.
:mod:`~.wire`        One question over Anthropic's SDK, and what became of it.
===================  ==============================================================

Nothing large is loaded by importing any of these. The SDK comes with the first key that is
found, the Keychain with the first look into it, and Google's library with its sign-in.
"""
