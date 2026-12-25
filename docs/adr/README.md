# Architecture decision records

Accepted decisions are immutable. A change creates a new ADR that supersedes
the old one; it does not rewrite history.

The [architecture guide](../architecture.md) describes what the code does today.

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](0001-conservative-support-inference.md) | Conservative support inference and claim boundary | Accepted; suggest-only default superseded by 0010, what starts a proposal by 0012, its rules by 0013 |
| [0002](0002-observations-and-dual-clocks.md) | Observation envelopes and dual clocks | Accepted |
| [0003](0003-transactional-authority-and-sqlite.md) | Exact action authority and SQLite lifecycle | Accepted; default mode superseded by 0010 |
| [0004](0004-privacy-context-broker.md) | Preview-bound external context disclosure | Accepted; since 0014 less can go, and reading each request first is one of two ways |
| [0005](0005-application-kernel-and-task-ownership.md) | Modular monolith, application kernel, structured ownership | Accepted; "no network" superseded by 0009 |
| [0006](0006-traceable-macos-release.md) | Locked, signed, notarized, attestable macOS releases | Accepted |
| [0007](0007-tiered-release-assurance.md) | Tiered release assurance for a solo-maintained project | Accepted |
| [0008](0008-qualified-camera-physiology.md) | Qualified camera physiology corroborates the support rules | Superseded by 0013 and 0015 |
| [0009](0009-linked-macs.md) | Several Macs, one person: shared state, one voice, a relay that cannot read | Accepted |
| [0010](0010-an-undo-may-arrive-first.md) | An undo may arrive first, and an accepted change stays | Accepted |
| [0011](0011-the-daemon-composes-what-is-shown.md) | The daemon composes what every surface shows | Accepted |
| [0012](0012-suggestions-come-from-what-happened.md) | Suggestions come from what happened, each with one step that can be taken back | Accepted; its fourth point amended by 0013 |
| [0013](0013-focus-and-strain.md) | Focus is how undivided the time was, strain is what can be pointed at, and the estimate only chooses | Accepted; 0016 lets a break come sooner by what was learned, and somebody be asked |
| [0014](0014-claude-with-a-standing-yes.md) | Claude may be asked without asking you, if you say so | Accepted |
| [0015](0015-the-camera-looks-when-there-is-a-reason.md) | The camera looks when there is a reason, and through macOS itself | Accepted; "never by the clock" superseded by 0016 |
| [0016](0016-an-open-camera-for-whoever-wants-one.md) | An open camera for whoever wants one, and what their own answers teach | Accepted |
