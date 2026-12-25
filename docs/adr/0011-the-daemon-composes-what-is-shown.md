# ADR 0011: The daemon composes what is shown

- Status: Accepted
- Date: 2026-12-22

## Context

The desktop app, the popup, the new tab, a panel inside web pages and the editor
each worked out for themselves what to say about the same facts. The same
suggestion had four appearances and three states; one of them could claim that
nothing had changed and be wrong a moment later. The panel inside web pages could
be pressed by the page itself.

## Decision

The daemon composes small documents, words included: the day, the suggestion, the
page of linked Macs. Surfaces draw them and report what was pressed. They hold no
state about the protocol and compose no sentence about it.

`contracts/views.json` holds one document for every state. Galleries and tests of
all surfaces draw exactly these.

Cortex draws nothing inside other people's web pages. A suggestion has one place,
a card above the windows of the Mac that has the floor; popup and editor show the
same document when opened.

The look has one source as well, described in [design](../design.md).

## Consequences

- A new state is added in one place and then visible as missing in every gallery.
- Surfaces without the daemon show the last document they were given, and say so.
- About 1,700 lines that drew into web pages, and the permission they needed, are
  gone.
