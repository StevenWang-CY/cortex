# Architecture decision records

Accepted decisions are immutable. A change creates a new ADR that supersedes
the old one; it does not rewrite history.

For the current implementation and verification status of these accepted
decisions, read the [October implementation record](../implementation-2026-10.md)
and [architecture guide](../../cortex/docs/architecture.md). The source-availability,
continuity and bounded-task repairs implement the existing decisions; the
original ADR dates and decision text remain historical records.

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](0001-conservative-support-inference.md) | Conservative support inference and claim boundary | Accepted; camera exclusion superseded by 0008, suggest-only default by 0010 |
| [0002](0002-observations-and-dual-clocks.md) | Observation envelopes and dual clocks | Accepted |
| [0003](0003-transactional-authority-and-sqlite.md) | Exact action authority and SQLite lifecycle | Accepted; default mode superseded by 0010 |
| [0004](0004-privacy-context-broker.md) | Preview-bound external context disclosure | Accepted |
| [0005](0005-application-kernel-and-task-ownership.md) | Modular monolith, application kernel, structured ownership | Accepted; "no network" superseded by 0009 |
| [0006](0006-traceable-macos-release.md) | Locked, signed, notarized, attestable macOS releases | Accepted |
| [0007](0007-tiered-release-assurance.md) | Tiered release assurance for a solo-maintained project | Accepted |
| [0008](0008-qualified-camera-physiology.md) | Qualified camera physiology corroborates the support rules | Accepted |
| [0009](0009-linked-macs.md) | Several Macs, one person: shared state, one voice, a relay that cannot read | Accepted |
| [0010](0010-an-undo-may-arrive-first.md) | An undo may arrive first, and an accepted change stays | Accepted |
| [0011](0011-the-daemon-composes-what-is-shown.md) | The daemon composes what every surface shows | Accepted |
