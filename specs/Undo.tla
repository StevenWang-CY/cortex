-------------------------------- MODULE Undo --------------------------------
(***************************************************************************)
(* One approved change, made in several places, that can be taken back.    *)
(*                                                                         *)
(* The desk (the Cortex daemon) has durably spent one permission and asks  *)
(* every participant (a browser profile, an editor window) to make its     *)
(* part. Any process may die at any moment, messages may be late, lost,    *)
(* repeated or overtaken, wall clocks may be set back, and the person may  *)
(* take over what Cortex made. Whatever happens:                           *)
(*                                                                         *)
(*   UndoneMeansGone    "taken back" is only said when nothing of ours     *)
(*                      stands, and nothing of ours can appear afterwards  *)
(*   MadeAtMostOnce     no part is ever made twice                         *)
(*   AppliedMeansThere  "applied" and "kept" are only said when every part *)
(*                      was made                                           *)
(*   AlwaysAWayBack     whatever can still be undone is written down       *)
(*   KeptStays          what was kept is never taken away again            *)
(*   EveryUndoEnds      once undone is asked for, it is reached            *)
(*                                                                         *)
(* The participant is countermand.Participant with its Journal; every      *)
(* action below is named after what it does there. A crash of the desk     *)
(* needs no action of its own: the desk writes before it sends, so dying   *)
(* loses only messages, and any message here may stay undelivered. When it *)
(* starts again it takes back what it finds unfinished: GiveUp.            *)
(*                                                                         *)
(* Left out: consent and expiry of the proposal, the epoch of the desk     *)
(* (the promises hold without it), undos that fail and are tried again,    *)
(* a second permission inside the same intervention, and everything that   *)
(* is a matter of days: when the desk gives up, and when a participant     *)
(* lets go of a change that nobody asks for any more.                      *)
(***************************************************************************)
EXTENDS Naturals, Sequences, TLC

CONSTANTS
  P,                    \* the participants; each makes one part
  \* What the design does. FALSE puts the mistake back in.
  RemembersEarlyUndo,   \* an undo that finds nothing is written down as "void"
  HoldsUntilExpiry,     \* an entry is kept while its permission lives
  RemembersForgetting,  \* a dropped entry leaves its place behind
  Reminds,              \* the desk repeats an undo until it is confirmed
  KeptIsFirm,           \* "kept" is on the drive before anybody hears of it
  \* What the world does.
  Ordered,              \* TRUE: one connection, in order; a new one loses all
  ClocksSetBack,        \* a participant's wall clock may be set back
  PersonTouches,        \* the person may take over, or close, what we made
  Budget, Unlimited     \* how many faults there can be, or no limit

VARIABLES
  desk,      \* what the desk durably believes
  outcome,   \* what each participant reported about making its part
  asked,     \* whom the desk asked to take their part back
  back,      \* who confirmed that
  wire,      \* messages, by direction and participant
  phase,     \* journal: where the participant's part stands
  word,      \* journal: its latest report
  heard,     \* journal: the desk has that report
  dropped,   \* journal: an entry with this place, or a later one, was dropped before
  late,      \* the participant's wall clock reads past the end
  busy,      \* volatile: what the participant is in the middle of
  there,     \* the world: does the part stand, and whose is it
  made,      \* the world: how often the part was made
  faults     \* how much of the budget is spent

deskVars == <<desk, outcome, asked, back>>
journal  == <<phase, word, heard, dropped>>
world    == <<there, made>>
vars     == <<deskVars, wire, journal, late, busy, world, faults>>

Gone     == {"failed", "undone", "void"}     \* nothing of ours is left behind
Closed   == Gone \cup {"left"}
Outcomes == {"done", "unsure", "refused"}
Got(m)   == "got " \o m                      \* the desk confirms report m

TypeOK ==
  /\ desk \in {"applying", "applied", "kept", "failed", "restoring", "restored"}
  /\ outcome \in [P -> Outcomes \cup {"nothing"}]
  /\ asked \subseteq P /\ back \subseteq asked
  /\ phase \in [P -> {"none", "begun", "done"} \cup Closed]
  /\ word \in [P -> Outcomes \cup {"undone", "nothing"}]
  /\ heard \in [P -> BOOLEAN] /\ dropped \in [P -> BOOLEAN]
  /\ late \in [P -> BOOLEAN]
  /\ busy \in [P -> {"idle", "making", "made", "undoing", "unmade"}]
  /\ there \in [P -> {"no", "ours", "theirs"}]
  /\ made \in [P -> Nat] /\ faults \in Nat

-----------------------------------------------------------------------------
(* The network. Ordered: one queue each way. Otherwise a set of messages   *)
(* that never leave it, so anything ever sent may arrive late, again, out  *)
(* of order, or not at all.                                                *)

Waiting(d, p, m) ==
  IF Ordered THEN wire[d][p] # <<>> /\ Head(wire[d][p]) = m
             ELSE m \in wire[d][p]

Taken(w, d, p) == IF Ordered THEN [w EXCEPT ![d][p] = Tail(@)] ELSE w

Put(w, d, p, m) ==
  IF Ordered THEN [w EXCEPT ![d][p] = Append(@, m)]
             ELSE [w EXCEPT ![d][p] = @ \cup {m}]

PutAll(w, d, S, m) ==
  [w EXCEPT ![d] = [p \in P |->
      IF p \notin S THEN w[d][p]
      ELSE IF Ordered THEN Append(w[d][p], m) ELSE w[d][p] \cup {m}]]

Init ==
  /\ desk = "applying" /\ outcome = [p \in P |-> "nothing"]
  /\ asked = {} /\ back = {}
  /\ wire = [down |-> [p \in P |-> IF Ordered THEN <<"do">> ELSE {"do"}],
             up   |-> [p \in P |-> IF Ordered THEN <<>> ELSE {}]]
  /\ phase = [p \in P |-> "none"] /\ word = [p \in P |-> "nothing"]
  /\ heard = [p \in P |-> FALSE] /\ dropped = [p \in P |-> FALSE]
  /\ late = [p \in P |-> FALSE] /\ busy = [p \in P |-> "idle"]
  /\ there = [p \in P |-> "no"] /\ made = [p \in P |-> 0]
  /\ faults = 0

-----------------------------------------------------------------------------
(* The desk.                                                               *)

\* Everybody is asked to take their part back, except whoever has said that
\* nothing was made, or that it is gone.
AskAll ==
  LET some == {p \in P : outcome[p] # "refused"} \ back IN
  /\ some # {}
  /\ desk' = "restoring" /\ asked' = some \cup back
  /\ wire' = PutAll(wire, "down", some, "undo")
  /\ UNCHANGED <<outcome, back, journal, late, busy, world, faults>>

\* The person wants it back. Nothing else takes back what was applied.
\* While that is under way they may ask again. Nobody is quicker than a connection,
\* so whatever was on it has arrived by then.
PersonUndoes ==
  /\ desk \in {"applying", "applied", "restoring"} /\ AskAll
  /\ (Ordered /\ desk = "restoring") =>
       \A p \in P : wire.down[p] = <<>> /\ wire.up[p] = <<>>

\* Not everybody has answered in time, or the daemon died and finds it unfinished.
GiveUp == desk = "applying" /\ AskAll

\* Nobody took it back in time, so it stays, and whoever made it may forget it.
Keep ==
  /\ desk = "applied" /\ desk' = "kept"
  /\ wire' = PutAll(wire, "down", P, "kept")
  /\ UNCHANGED <<outcome, asked, back, journal, late, busy, world, faults>>

\* A report about making a part. It decides something only while the desk is
\* still waiting for it, but it is always confirmed.
HearOutcome(p) ==
  \E m \in Outcomes :
    /\ Waiting("up", p, m)
    /\ LET w    == Put(Taken(wire, "up", p), "down", p, Got(m))
           now  == [outcome EXCEPT ![p] = m]
           all  == \A q \in P : now[q] # "nothing"
           some == {q \in P : now[q] \in {"done", "unsure"}}
           next == CASE ~all -> "applying"
                     [] all /\ \A q \in P : now[q] = "done" -> "applied"
                     [] all /\ some = {} -> "failed"
                     [] OTHER -> "restoring"
       IN IF desk = "applying" /\ outcome[p] = "nothing"
          THEN /\ outcome' = now /\ desk' = next
               /\ asked' = IF next = "restoring" THEN some ELSE asked
               /\ wire' = IF next = "restoring" THEN PutAll(w, "down", some, "undo") ELSE w
               /\ UNCHANGED back
          ELSE \* Too late to change anything, but the next undo goes by it.
               /\ outcome' = IF outcome[p] = "nothing" THEN now ELSE outcome
               /\ wire' = w /\ UNCHANGED <<desk, asked, back>>
    /\ UNCHANGED <<journal, late, busy, world, faults>>

\* A participant reports that nothing of ours is left in its place.
HearUndone(p) ==
  /\ Waiting("up", p, "undone")
  /\ wire' = Put(Taken(wire, "up", p), "down", p, Got("undone"))
  /\ IF desk = "restoring" /\ p \in asked
     THEN /\ back' = back \cup {p}
          /\ desk' = IF back' = asked THEN "restored" ELSE desk
     ELSE UNCHANGED <<back, desk>>
  /\ UNCHANGED <<outcome, asked, journal, late, busy, world, faults>>

\* A connection that stays up is no proof that the command was carried out.
\* Reminders are slow, so whatever was on the connection has arrived by then.
Remind(p) ==
  /\ Reminds /\ Ordered
  /\ desk = "restoring" /\ p \in asked \ back
  /\ wire.down[p] = <<>> /\ wire.up[p] = <<>>
  /\ wire' = Put(wire, "down", p, "undo")
  /\ UNCHANGED <<deskVars, journal, late, busy, world, faults>>

-----------------------------------------------------------------------------
(* A participant. It handles one command at a time. Every step that primes *)
(* a journal variable is one durable write, and the process may die        *)
(* between any two of them.                                                *)

\* Its own clock says so, or it once dropped an entry with this very place.
Ended(p) == late[p] \/ (RemembersForgetting /\ dropped[p])

\* What came of a step and the report about it are one write.
Say(p, m) == word' = [word EXCEPT ![p] = m] /\ heard' = [heard EXCEPT ![p] = FALSE]

HearDo(p) ==
  /\ busy[p] = "idle" /\ Waiting("down", p, "do")
  /\ LET w == Taken(wire, "down", p) IN
     IF phase[p] = "none" /\ ~Ended(p)
     THEN \* Write down what is about to be made, and what would undo it.
          /\ phase' = [phase EXCEPT ![p] = "begun"]
          /\ busy' = [busy EXCEPT ![p] = "making"]
          /\ wire' = w /\ UNCHANGED <<word, heard, dropped>>
     ELSE \* Expired: say nothing. Known: repeat the latest report.
          /\ wire' = IF phase[p] = "none" \/ word[p] = "nothing" THEN w
                     ELSE Put(w, "up", p, word[p])
          /\ UNCHANGED <<journal, busy>>
  /\ UNCHANGED <<deskVars, late, world, faults>>

Make(p) ==
  /\ busy[p] = "making"
  /\ there' = [there EXCEPT ![p] = "ours"]
  /\ made' = [made EXCEPT ![p] = @ + 1]
  /\ busy' = [busy EXCEPT ![p] = "made"]
  /\ UNCHANGED <<deskVars, wire, journal, late, faults>>

CannotMake(p) ==
  /\ busy[p] = "making" /\ busy' = [busy EXCEPT ![p] = "idle"]
  /\ phase' = [phase EXCEPT ![p] = "failed"] /\ Say(p, "refused")
  /\ wire' = Put(wire, "up", p, "refused")
  /\ UNCHANGED <<deskVars, dropped, late, world, faults>>

Finish(p) ==
  /\ busy[p] = "made" /\ busy' = [busy EXCEPT ![p] = "idle"]
  /\ phase' = [phase EXCEPT ![p] = "done"] /\ Say(p, "done")
  /\ wire' = Put(wire, "up", p, "done")
  /\ UNCHANGED <<deskVars, dropped, late, world, faults>>

\* It died in the middle. It looks around and says what it found, before
\* anybody has to ask.
Settle(p) ==
  /\ busy[p] = "idle" /\ phase[p] = "begun" /\ word[p] = "nothing"
  /\ \E found \in BOOLEAN :
       /\ found => there[p] # "no"
       /\ ~found => there[p] # "ours"       \* the person may have closed it
       /\ phase' = IF found THEN phase ELSE [phase EXCEPT ![p] = "failed"]
       /\ LET m == IF found THEN "unsure" ELSE "refused" IN
            Say(p, m) /\ wire' = Put(wire, "up", p, m)
  /\ UNCHANGED <<deskVars, dropped, late, busy, world, faults>>

HearUndo(p) ==
  /\ busy[p] = "idle" /\ Waiting("down", p, "undo")
  /\ LET w == Taken(wire, "down", p) IN
     IF phase[p] \in {"begun", "done"}
     THEN /\ busy' = [busy EXCEPT ![p] = "undoing"]
          /\ wire' = w /\ UNCHANGED journal
     ELSE \* Nothing is there. If the original comes later, it is refused.
          /\ phase' = IF phase[p] = "none" /\ RemembersEarlyUndo
                      THEN [phase EXCEPT ![p] = "void"] ELSE phase
          /\ IF phase'[p] = "none" THEN UNCHANGED <<word, heard>>
             ELSE \/ Say(p, "undone")
                  \/ word[p] = "undone" /\ UNCHANGED <<word, heard>>  \* the same command again
          /\ wire' = Put(w, "up", p, "undone")
          /\ UNCHANGED <<dropped, busy>>
  /\ UNCHANGED <<deskVars, late, world, faults>>

\* Look before undoing: only what is still ours is taken away. Whoever died over
\* its part may find that it was never made, and that is what it writes down.
Unmake(p) ==
  /\ busy[p] = "undoing"
  /\ there' = [there EXCEPT ![p] = IF @ = "ours" THEN "no" ELSE @]
  /\ busy' = [busy EXCEPT ![p] = "unmade"]
  /\ UNCHANGED <<deskVars, wire, journal, late, made, faults>>

RecordUndone(p) ==
  /\ busy[p] = "unmade" /\ busy' = [busy EXCEPT ![p] = "idle"]
  /\ \E end \in {"undone", "failed", "left"} :
       /\ end = "left" => there[p] = "theirs"
       /\ phase' = [phase EXCEPT ![p] = end]
  /\ Say(p, "undone") /\ wire' = Put(wire, "up", p, "undone")
  /\ UNCHANGED <<deskVars, dropped, late, world, faults>>

\* The desk has the latest report. Dropping the entry now is the mistake that
\* 0.6.0 made: the original command may still be on its way.
HearGot(p) ==
  /\ busy[p] = "idle"
  /\ \E m \in Outcomes \cup {"undone"} :
       /\ Waiting("down", p, Got(m)) /\ wire' = Taken(wire, "down", p)
       /\ IF word[p] = m /\ ~HoldsUntilExpiry /\ phase[p] \in Gone
          THEN /\ phase' = [phase EXCEPT ![p] = "none"]
               /\ word' = [word EXCEPT ![p] = "nothing"]
               /\ heard' = [heard EXCEPT ![p] = FALSE]
          ELSE /\ heard' = [heard EXCEPT ![p] = @ \/ word[p] = m]
               /\ UNCHANGED <<phase, word>>
  /\ UNCHANGED <<deskVars, dropped, late, busy, world, faults>>

\* It is the person's from now on, and nobody has to confirm that. That holds
\* also if nobody can tell whether it was made.
HearKept(p) ==
  /\ busy[p] = "idle" /\ Waiting("down", p, "kept")
  /\ wire' = Taken(wire, "down", p)
  /\ IF phase[p] \in {"begun", "done"}
     THEN /\ phase' = [phase EXCEPT ![p] = "left"]
          /\ heard' = [heard EXCEPT ![p] = TRUE]
     ELSE UNCHANGED <<phase, heard>>
  /\ UNCHANGED <<deskVars, word, dropped, late, busy, world, faults>>

\* Forget what the permission can never touch again. Where nothing is left, "it
\* is gone" stays true without the entry, so nobody has to confirm it first.
Sweep(p) ==
  /\ busy[p] = "idle" /\ late[p]
  /\ phase[p] \in Gone \/ (phase[p] = "left" /\ heard[p])
  /\ phase' = [phase EXCEPT ![p] = "none"]
  /\ word' = [word EXCEPT ![p] = "nothing"]
  /\ heard' = [heard EXCEPT ![p] = FALSE]
  /\ dropped' = [dropped EXCEPT ![p] = TRUE]
  /\ UNCHANGED <<deskVars, wire, late, busy, world, faults>>

-----------------------------------------------------------------------------
(* Misfortune.                                                             *)

\* Without a budget faults never stop, which is what safety must survive.
Spend == \/ Budget = Unlimited /\ UNCHANGED faults
         \/ Budget # Unlimited /\ faults < Budget /\ faults' = faults + 1

\* A connection is replaced. What was on it is gone; both ends say again what
\* is still open. The original command is never sent twice.
NewConnection(p) ==
  wire' = [down |-> [wire.down EXCEPT ![p] =
              IF desk = "restoring" /\ p \in asked THEN <<"undo">>
              ELSE IF desk = "kept" THEN <<"kept">> ELSE <<>>],
           up   |-> [wire.up EXCEPT ![p] =
              IF word[p] # "nothing" /\ ~heard[p] THEN <<word[p]>> ELSE <<>>]]

Reconnect(p) ==
  /\ Ordered /\ Spend /\ NewConnection(p)
  /\ UNCHANGED <<deskVars, journal, late, busy, world>>

\* The process dies, and its connection with it.
Die(p) ==
  /\ busy[p] # "idle" /\ Spend
  /\ busy' = [busy EXCEPT ![p] = "idle"]
  /\ IF Ordered THEN NewConnection(p) ELSE UNCHANGED wire
  /\ UNCHANGED <<deskVars, journal, late, world>>

\* A command fails half way, but the process and its connection live on, so
\* nobody notices.
Stumble(p) ==
  /\ Ordered /\ busy[p] # "idle" /\ Spend
  /\ busy' = [busy EXCEPT ![p] = "idle"]
  /\ UNCHANGED <<deskVars, wire, journal, late, world>>

\* The power fails, and takes the last thing the desk has written.
PowerFails ==
  /\ ~KeptIsFirm /\ Spend
  /\ desk = "kept" /\ desk' = "applied"
  /\ UNCHANGED <<outcome, asked, back, wire, journal, late, busy, world>>

TimePasses(p) ==
  /\ ~late[p] /\ late' = [late EXCEPT ![p] = TRUE]
  /\ UNCHANGED <<deskVars, wire, journal, busy, world, faults>>

ClockSetBack(p) ==
  /\ ClocksSetBack /\ late[p] /\ late' = [late EXCEPT ![p] = FALSE]
  /\ UNCHANGED <<deskVars, wire, journal, busy, world, faults>>

PersonTakesOver(p) ==
  /\ PersonTouches /\ there[p] = "ours" /\ busy[p] = "idle"
  /\ there' = [there EXCEPT ![p] = "theirs"]
  /\ UNCHANGED <<deskVars, wire, journal, late, busy, made, faults>>

\* While it is being taken back they ask for it themselves, so it goes although
\* they use it. Whoever has answered already is not asked again. Their word holds
\* for ten minutes, and then it is theirs again if they use it: PersonTakesOver.
PersonAsksToo(p) ==
  /\ desk = "restoring" /\ there[p] = "theirs"
  /\ busy[p] = "idle" /\ phase[p] \in {"begun", "done"}
  /\ there' = [there EXCEPT ![p] = "ours"]
  /\ UNCHANGED <<deskVars, wire, journal, late, busy, made, faults>>

-----------------------------------------------------------------------------
Desk(p)   == HearOutcome(p) \/ HearUndone(p) \/ Remind(p)
Handle(p) == HearDo(p) \/ HearUndo(p) \/ HearGot(p) \/ HearKept(p) \/ Settle(p)
Work(p)   == Make(p) \/ CannotMake(p) \/ Finish(p) \/ Unmake(p) \/ RecordUndone(p)
Fate(p)   == \/ Die(p) \/ Stumble(p) \/ Reconnect(p)
             \/ TimePasses(p) \/ ClockSetBack(p) \/ PersonTakesOver(p)
             \/ PersonAsksToo(p)

Next == \/ PersonUndoes \/ GiveUp \/ Keep \/ PowerFails
        \/ \E p \in P : Desk(p) \/ Handle(p) \/ Work(p) \/ Sweep(p) \/ Fate(p)

Spec == Init /\ [][Next]_vars

-----------------------------------------------------------------------------
UndoneMeansGone   == desk \in {"restored", "failed"} => \A p \in P : there[p] # "ours"
MadeAtMostOnce    == \A p \in P : made[p] <= 1
AppliedMeansThere == desk \in {"applied", "kept"} => \A p \in P : there[p] # "no"
AlwaysAWayBack    == desk # "kept" =>
                       \A p \in P : there[p] = "ours" => phase[p] \in {"begun", "done"}
KeptStays         == [][desk = "kept" => \A p \in P : there'[p] = "no" => there[p] = "no"]_vars

\* While the budget lasts anything may happen. Once it is spent, whoever can take
\* a next step does so in the end: the desk about each participant, each
\* participant about its own part, and the desk's deadline.
Fair == /\ WF_vars(GiveUp)
        /\ \A p \in P : WF_vars(Desk(p)) /\ WF_vars(Handle(p) \/ Work(p))

FairSpec == Spec /\ Fair

EveryUndoEnds  == (desk = "restoring") ~> (desk = "restored")
EveryStoryEnds == <>(desk \in {"applied", "kept", "failed", "restored"})

\* For the model checker: participants are interchangeable.
Symmetry == Permutations(P)

=============================================================================
