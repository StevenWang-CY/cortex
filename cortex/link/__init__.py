"""One person, several Macs.

This package lets the Macs a person works on share one day, one pause and one
allowance of interruptions, through a relay that cannot read any of it.

The modules are layered, and each may import only the ones above it:

``stamps``    time that several machines can agree on
``wire``      how a letter to or from the relay is written
``shared``    what the Macs agree on, as state that merges in any order
``envelope``  keys, sealing and signing
``chain``     one append-only log per Mac, and the replica of all of them
``roster``    who belongs, as a chain of signed statements
``relay``     the relay, as one pure state machine
``meeting``   how two Macs meet for the first time
``strokes``   when the person was at this Mac
``outcome``   what one Mac's end of the link answers: to keep, to send, to tell
``floor``     which Mac speaks: the holder's side of the lease
``purse``     limits that hold on all Macs together, even out of touch
``books``     this Mac's log and copies of the others, in step with the relay
``membership``  which Macs belong, and what this one would like changed
``node``      one Mac's end of the link

Up to here everything is free of input and output, so the code that runs on a
person's Macs is the same code the simulator runs under crashes, sleep, wrong
clocks and lost connections. What follows reaches the world, each module one
part of it:

``vault``       this Mac's keys in the Keychain, and whether all here is its own
``connection``  the way to the relay
``driver``      runs the node: keeps, then sends, then tells
``account``     the two limits, for as long as there is no node that keeps them
``service``     what the rest of Cortex talks to, linked or not
``server``      the relay, as a program anyone can run
"""
