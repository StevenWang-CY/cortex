"""Undo for the end that receives the call.

An undo is remembered even if there is nothing to undo yet, and what it names is
refused from then on, however late it comes.

``Ledger`` is the front door for a script or an agent: one process, one file.

Where a command has to travel to another process, ``countermand.participant``
carries it out there, ``countermand.journal`` is what that process remembers,
and ``countermand.coordinator`` is what the sender may conclude from the
answers. ``countermand.lab`` is the laboratory all of this was tested in.
"""

from countermand.ledger import Effect, KeyReused, Ledger, LedgerError, Record, TakenBack

__all__ = ["Effect", "KeyReused", "Ledger", "LedgerError", "Record", "TakenBack"]
