------------------------------ MODULE UndoTrace ------------------------------
(***************************************************************************)
(* Did the real code only ever do what Undo allows?                        *)
(*                                                                         *)
(* The simulator writes down what the real coordinator and the real        *)
(* participant did: one record per durable write and per change to the     *)
(* world. Here every record must be a step of Undo that ends in the state  *)
(* it recorded. If the code does something else there is no next step, and *)
(* TLC reports a deadlock whose last state is the one right before it.     *)
(*                                                                         *)
(* All runs are checked at once: each one is an initial state. The         *)
(* promises of Undo are checked along the way, on real states.             *)
(***************************************************************************)
EXTENDS Undo, Traces

VARIABLES run, line

Now == Traces[run][line]

Step(e) ==
  CASE e.do = "PersonUndoes"    -> PersonUndoes
    [] e.do = "GiveUp"          -> GiveUp
    [] e.do = "HearOutcome"     -> HearOutcome(e.p)
    [] e.do = "HearUndone"      -> HearUndone(e.p)
    [] e.do = "HearDo"          -> HearDo(e.p)
    [] e.do = "Make"            -> Make(e.p)
    [] e.do = "CannotMake"      -> CannotMake(e.p)
    [] e.do = "Finish"          -> Finish(e.p)
    [] e.do = "Settle"          -> Settle(e.p)
    [] e.do = "HearUndo"        -> HearUndo(e.p)
    [] e.do = "Unmake"          -> Unmake(e.p)
    [] e.do = "RecordUndone"    -> RecordUndone(e.p)
    [] e.do = "HearGot"         -> HearGot(e.p)
    [] e.do = "Keep"            -> Keep
    [] e.do = "HearKept"        -> HearKept(e.p)
    [] e.do = "Sweep"           -> Sweep(e.p)
    [] e.do = "Die"             -> Die(e.p)
    [] e.do = "TimePasses"      -> TimePasses(e.p)
    [] e.do = "PersonTakesOver" -> PersonTakesOver(e.p)
    [] e.do = "PersonAsksToo"   -> PersonAsksToo(e.p)

\* What was recorded afterwards must be what the step leads to. Everything that
\* a step of Undo leaves open has to be in the record, so that every record has
\* one successor at most and a dead end is always the fault of the code.
Matches(e) ==
  /\ desk' = e.desk
  /\ \A p \in P : /\ phase'[p] = e.phase[p] /\ heard'[p] = e.heard[p]
                  /\ there'[p] = e.there[p]

TraceInit == Init /\ run \in DOMAIN Traces /\ line = 1

TraceNext == \/ /\ line <= Len(Traces[run])
                /\ Step(Now) /\ Matches(Now)
                /\ line' = line + 1 /\ run' = run
             \/ /\ line > Len(Traces[run])
                /\ UNCHANGED <<vars, run, line>>

TraceSpec == TraceInit /\ [][TraceNext]_<<vars, run, line>>

=============================================================================
