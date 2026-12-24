# ADR 0009: Several Macs, one person

- Status: Accepted
- Date: 2026-12-22
- Supersedes: "No network microservice split is introduced" in the consequences
  of [ADR 0005](0005-application-kernel-and-task-ownership.md), as far as it
  excluded a network path of any kind. The daemon stays one local process.

## Context

People who work with a laptop and a desk machine get Cortex twice: two pauses to
press, two allowances of interruptions, two half days. A pause on one Mac does
not silence the other, and the budget for a paid model is spent twice.

Each half of the problem needs a different guarantee. A finished session may
arrive an hour late. A pause may not be lost. A limit must hold while a Mac is
on a train. And at any moment only one Mac may speak.

## Decision

**Linking is optional.** A Mac that is not linked opens no connection and stores
no key for it.

**One signed log per Mac, merged as state.** Every Mac appends to its own log and
holds a copy of the others'. A change is a small piece of mergeable state, so
order and repetition do not matter. What a word means decides how it merges:

| Shared | Rule |
| --- | --- |
| Pauses | added and lifted by name; lifting touches only pauses that Mac has seen |
| Goals, limits | the latest writer, each one separately |
| Quiet hours of the week | the latest writer, the week as a whole |
| Days, sessions, moments when Cortex spoke | only ever added; forgetting wins, and erases |
| Withdrawn permission | added by name, and kept for good |
| Permission | never travels, and is void if there is a withdrawal it did not know of |

**Who belongs is a chain of signed statements.** Each names the one before it and
lets one Mac in or shuts one out. The relay and the Macs follow it by the same
rules, so nobody has to take the relay's word. Shutting a Mac out hands the others
a new key and signs where its log ends. A Mac cannot shut itself out, because it
would know that key; it says goodbye and another one does it.

**One small relay decides what needs a single place to decide.** It keeps sealed
entries, grants the floor (a lease of 90 seconds with a fencing token: the right
to show a suggestion), and hands out shares of the limits that never add up to
more than the whole. It cannot read anything: entries are encrypted and signed on
the Macs, and it sees sizes, times and bare numbers.

**When the relay cannot be reached, a linked Mac stays quiet.** The day goes on
and is shared later. A person who prefers it can let the Mac they are using make
one suggestion an hour from the share it holds.

**A pure core, and shells around it.** Everything that decides is free of input and output
and runs unchanged in the simulator. `service.py` joins it to the daemon,
`server.py` makes a relay out of it; the Cloudflare Worker is a translation held
to the same answers by recorded vectors.

## Alternatives

- **Kafka, NATS, etcd.** They assume servers somebody runs. NATS and etcd have the
  right primitives, but each would still need the same client-side rules, and a
  person would operate a cluster for two laptops.
- **Raft among the Macs.** With two Macs there is no majority once one sleeps, and
  one of them sleeps most of the time.
- **iCloud.** CloudKit needs a provisioning profile that ad-hoc builds cannot
  have. iCloud Drive has no compare-and-swap, so nothing can hold a lease.
- **Direct connections** (Bonjour, Tailscale, iroh). Both Macs must be awake, and
  nobody decides.
- **Last writer wins for everything.** In 20,000 random schedules it lost a pause
  the resuming Mac had never seen in 14 of 100.

## Consequences

- Cortex may open one outgoing connection, to a relay the person chose. Every
  privacy statement that says "never leaves this Mac" has to name what still never
  does: camera, pulse, breathing, typing rhythm, inferred states, calibration,
  keys, code, page text, permissions.
- The relay can be run by the person or on a free Cloudflare plan. There is no
  relay operated by the project.
- Two implementations of the relay exist and can drift. The vectors, checked in
  continuous integration with planted mistakes, are what prevents it.
- Leases count on time that includes sleep, and nobody can set that clock. The one
  on the wall may be wrong, on a Mac or at the relay. While the two disagree, what a
  Mac writes waits, except for a pause and whatever else cannot. The alternatives
  were worse: to refuse a Mac whose clock was wrong for a minute shuts out all it
  says afterwards, and to believe it puts next year into the middle of this one.
- If a link's keys are lost on all Macs, what the relay holds is unreadable. Every
  Mac has everything, so linking again loses nothing.

Details, fault model and promises: [Linked Macs](../linked-macs.md).
