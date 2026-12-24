"""What one part of Cortex needs of another, without knowing who it is.

======================================  ==================================================
:mod:`~.clients`                        The programs that are connected.
:mod:`~.intervention_transaction_port`  Where suggestions and what became of them are kept.
:mod:`~.mac`                            Whether somebody is there, and what is in front.
:mod:`~.spending`                       What may still be said and paid for.
:mod:`~.store`                          Where anything small is written down.
:mod:`~.went`                           Where stands what went to Claude.
======================================  ==================================================

There is nothing in here that does something, and nothing that knows ``cortex.services``.
"""
