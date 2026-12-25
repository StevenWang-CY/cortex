-------------------------------- MODULE Floor --------------------------------
(***************************************************************************)
(* Which Mac may speak, and which one may say where the person left off.   *)
(*                                                                         *)
(* The relay lends the floor for a fixed time and numbers every new        *)
(* holder. The holder must know, alone and at the moment it speaks,        *)
(* whether the loan still runs. Its lid may have been closed for hours,    *)
(* its clock may run slow, its process may have died, and answers may be   *)
(* read long after they were written.                                      *)
(*                                                                         *)
(*   OneVoice       never do two Macs believe they hold the floor          *)
(*   BeliefIsTrue   a Mac that believes it holds the floor is right        *)
(*   NoOldNews      the kept workspace never goes back to an older holder  *)
(*                                                                         *)
(* Time is a count of ticks. Every Mac has its own count, which may miss   *)
(* one tick in MissesOneIn. Speaking is safe because the holder stops      *)
(* Margin ticks early. Writing the head needs no clock at all: the relay   *)
(* compares numbers.                                                       *)
(*                                                                         *)
(* The code is cortex/link/relay.py and cortex/link/floor.py. Left out:    *)
(* whether the person is at a Mac, so that nothing here says who gets the  *)
(* floor, only that never two have it; and a relay restored from an old    *)
(* copy, which waits a whole loan once a Mac shows it a later number.      *)
(***************************************************************************)
EXTENDS Naturals, Sequences, TLC

CONSTANTS
  Macs,
  Nobody,
  Lease,               \* ticks the relay counts for one loan
  Margin,              \* ticks the holder stops before that
  MissesOneIn,         \* a slow clock misses one tick in so many
  \* What the design does. FALSE puts the mistake back in.
  CountsSleep,         \* the Mac's clock runs on while the lid is closed
  CountsFromSending,   \* a loan is counted from when it was asked for
  VoidsRequests,       \* stepping back voids requests still on their way
  NumbersYields,       \* a yield says which requests it takes back
  Fenced,              \* the relay compares the number on every head
  KeepsWhatIsLeft,     \* the relay goes on with a loan where it was before a restart
  \* What the world does.
  Ordered,             \* TRUE: each Mac has one connection, in order
  MaxToken, MaxAsks    \* how far the model checker looks

VARIABLES
  holder, token, left,      \* the relay: whose floor, its number, ticks left
  head,                     \* the relay: the number of the last head it kept
  asked, yielded,           \* the relay: the last request and yield it read
  wire,                     \* messages, by direction and Mac
  awake,                    \* is the lid open
  mine, good,               \* the number a Mac believes in, and ticks left of it
  known,                    \* the highest number a Mac has been given
  sent, number,             \* ticks a loan would have left, by request
  even                      \* ticks since this Mac's clock last missed one

relay == <<holder, token, left, head, asked, yielded>>
mac   == <<mine, good, known, sent, number>>
vars  == <<relay, wire, awake, mac, even>>

Void == Lease + 1            \* no answer to this request is wanted any more

Believes(m) == awake[m] /\ mine[m] # 0 /\ good[m] > 0

TypeOK ==
  /\ holder \in Macs \cup {Nobody} /\ token \in 0..MaxToken + 1 /\ left \in 0..Lease
  /\ head \in 0..MaxToken + 1
  /\ awake \in [Macs -> BOOLEAN]
  /\ mine \in [Macs -> 0..MaxToken + 1] /\ known \in [Macs -> 0..MaxToken + 1]
  /\ good \in [Macs -> 0..Lease]
  /\ sent \in [Macs -> [1..MaxAsks -> 0..Lease \cup {Void}]]
  /\ number \in [Macs -> 0..MaxAsks]
  /\ even \in [Macs -> 0..MissesOneIn]
  /\ asked \in [Macs -> 0..MaxAsks] /\ yielded \in [Macs -> 0..MaxAsks]

-----------------------------------------------------------------------------
Empty == IF Ordered THEN <<>> ELSE {}

Waiting(d, m) ==
  IF Ordered THEN IF wire[d][m] = <<>> THEN {} ELSE {Head(wire[d][m])}
             ELSE wire[d][m]

Taken(w, d, m) == IF Ordered THEN [w EXCEPT ![d][m] = Tail(@)] ELSE w

Put(w, d, m, x) ==
  IF Ordered THEN [w EXCEPT ![d][m] = Append(@, x)]
             ELSE [w EXCEPT ![d][m] = @ \cup {x}]

Init ==
  /\ holder = Nobody /\ token = 0 /\ left = 0 /\ head = 0
  /\ wire = [up |-> [m \in Macs |-> Empty], down |-> [m \in Macs |-> Empty]]
  /\ awake = [m \in Macs |-> TRUE]
  /\ mine = [m \in Macs |-> 0] /\ good = [m \in Macs |-> 0]
  /\ known = [m \in Macs |-> 0]
  /\ sent = [m \in Macs |-> [n \in 1..MaxAsks |-> Void]]
  /\ number = [m \in Macs |-> 0]
  /\ even = [m \in Macs |-> MissesOneIn]
  /\ asked = [m \in Macs |-> 0] /\ yielded = [m \in Macs |-> 0]

-----------------------------------------------------------------------------
(* Time.                                                                   *)

Less(x) == IF x \in 1..Lease THEN x - 1 ELSE x

\* The relay does not know how long it was away, so time over a restart counts as
\* nothing. Any tick may be one of those.
Tick ==
  \E slow \in SUBSET {m \in Macs : even[m] >= MissesOneIn} :
    LET counts(m) == m \notin slow /\ (awake[m] \/ CountsSleep) IN
    /\ left' \in {left, Less(left)}
    /\ good' = [m \in Macs |-> IF counts(m) THEN Less(good[m]) ELSE good[m]]
    /\ sent' = [m \in Macs |-> IF counts(m)
                               THEN [n \in 1..MaxAsks |-> Less(sent[m][n])] ELSE sent[m]]
    /\ even' = [m \in Macs |-> IF m \in slow THEN 0
                               ELSE IF even[m] < MissesOneIn THEN even[m] + 1 ELSE even[m]]
    /\ UNCHANGED <<holder, token, head, asked, yielded, wire, awake, mine, known, number>>

-----------------------------------------------------------------------------
(* The relay.                                                              *)

\* Where messages can overtake each other the relay must compare numbers. On one
\* connection the newest message is always the last, and they stay 0.
Newest(f, m, n) == IF NumbersYields /\ n > f[m] THEN [f EXCEPT ![m] = n] ELSE f

HearAsk(m) ==
  \E x \in Waiting("up", m) :
    /\ x.op = "ask"
    /\ asked' = Newest(asked, m, x.n)
    /\ IF /\ holder \in {m, Nobody} \/ left = 0
          /\ NumbersYields => x.n > yielded[m]
       THEN LET t == IF holder = m THEN token ELSE token + 1 IN
            /\ holder' = m /\ token' = t /\ left' = Lease
            /\ wire' = Put(Taken(wire, "up", m), "down", m, [op |-> "loan", t |-> t, n |-> x.n])
       ELSE \* Somebody else has it. The person may have moved, so it is asked for.
            /\ UNCHANGED <<holder, token, left>>
            /\ wire' = IF holder \in Macs \ {m}
                       THEN Put(Taken(wire, "up", m), "down", holder, [op |-> "please", t |-> token])
                       ELSE Taken(wire, "up", m)
    /\ UNCHANGED <<head, yielded, awake, mac, even>>

HearYield(m) ==
  \E x \in Waiting("up", m) :
    /\ x.op = "yield"
    /\ yielded' = Newest(yielded, m, x.n)
    /\ IF holder = m /\ x.t = token /\ (NumbersYields => asked[m] <= x.n)
       THEN holder' = Nobody /\ left' = 0
       ELSE UNCHANGED <<holder, left>>
    /\ wire' = Taken(wire, "up", m)
    /\ UNCHANGED <<token, head, asked, awake, mac, even>>

HearHead(m) ==
  \E x \in Waiting("up", m) :
    /\ x.op = "head"
    /\ head' = IF ~Fenced \/ (holder = m /\ x.t = token) THEN x.t ELSE head
    /\ wire' = Taken(wire, "up", m)
    /\ UNCHANGED <<holder, token, left, asked, yielded, awake, mac, even>>

\* All connections are gone. The clock on the wall may show any time now, and a
\* relay that believed it would think that every loan is long over.
Restart ==
  /\ left' = IF KeepsWhatIsLeft THEN left ELSE 0
  /\ UNCHANGED <<holder, token, head, asked, yielded, awake, mac, even>>
  /\ IF Ordered
     THEN wire' = [d \in {"up", "down"} |-> [m \in Macs |-> Empty]]
     ELSE UNCHANGED wire

-----------------------------------------------------------------------------
(* A Mac.                                                                  *)

Ask(m) ==
  /\ awake[m] /\ number[m] < MaxAsks
  /\ LET n == number[m] + 1 IN
       /\ number' = [number EXCEPT ![m] = n]
       /\ sent' = [sent EXCEPT ![m][n] = Lease - Margin]
       /\ wire' = Put(wire, "up", m, [op |-> "ask", n |-> n])
  /\ UNCHANGED <<relay, awake, mine, good, known, even>>

HearLoan(m) ==
  /\ awake[m]
  /\ \E x \in Waiting("down", m) :
       /\ x.op = "loan"
       /\ wire' = Taken(wire, "down", m)
       /\ IF x.t >= known[m] /\ sent[m][x.n] # Void
          THEN LET lasts == IF CountsFromSending THEN sent[m][x.n] ELSE Lease - Margin
               IN  /\ good' = [good EXCEPT ![m] =
                                 IF x.t = mine[m] /\ @ > lasts THEN @ ELSE lasts]
                   /\ mine' = [mine EXCEPT ![m] = x.t]
                   /\ known' = [known EXCEPT ![m] = x.t]
                   /\ sent' = [sent EXCEPT ![m][x.n] = Void]
          ELSE UNCHANGED <<good, mine, known, sent>>
  /\ UNCHANGED <<relay, awake, number, even>>

NoAnswerWanted == [n \in 1..MaxAsks |-> Void]

\* Step back at once, then say so. Requests still on their way are void: their
\* answers were written before the relay heard of this.
GiveUp(m) ==
  /\ awake[m] /\ mine[m] # 0
  /\ mine' = [mine EXCEPT ![m] = 0] /\ good' = [good EXCEPT ![m] = 0]
  /\ sent' = IF VoidsRequests THEN [sent EXCEPT ![m] = NoAnswerWanted] ELSE sent
  /\ wire' = Put(wire, "up", m, 
                       [op |-> "yield", t |-> mine[m], n |-> number[m]])
  /\ UNCHANGED <<relay, awake, known, number, even>>

\* The relay asks this Mac to step back from a loan. It may have no idea that it
\* has it: that was given to a process that has died since.
HearPlease(m) ==
  /\ awake[m]
  /\ \E x \in Waiting("down", m) :
       /\ x.op = "please"
       /\ \/ \* The person is here after all, or this is about an older loan.
             /\ wire' = Taken(wire, "down", m)
             /\ UNCHANGED <<mine, good, known, sent>>
          \/ /\ x.t >= known[m]
             /\ mine' = [mine EXCEPT ![m] = 0] /\ good' = [good EXCEPT ![m] = 0]
             /\ known' = [known EXCEPT ![m] = x.t]
             /\ sent' = IF VoidsRequests THEN [sent EXCEPT ![m] = NoAnswerWanted] ELSE sent
             /\ wire' = Put(Taken(wire, "down", m), "up", m,
                             [op |-> "yield", t |-> x.t, n |-> number[m]])
  /\ UNCHANGED <<relay, awake, number, even>>

\* Say where the person left off. The message may take for ever to arrive.
SayHead(m) ==
  /\ Believes(m)
  /\ LET x == [op |-> "head", t |-> mine[m]] IN
       /\ IF Ordered THEN \A i \in DOMAIN wire.up[m] : wire.up[m][i] # x
                     ELSE x \notin wire.up[m]
       /\ wire' = Put(wire, "up", m, x)
  /\ UNCHANGED <<relay, awake, mac, even>>

-----------------------------------------------------------------------------
(* Misfortune.                                                             *)

CloseLid(m) == /\ awake[m] /\ awake' = [awake EXCEPT ![m] = FALSE]
               /\ UNCHANGED <<relay, wire, mac, even>>

OpenLid(m) == /\ ~awake[m] /\ awake' = [awake EXCEPT ![m] = TRUE]
              /\ UNCHANGED <<relay, wire, mac, even>>

\* A new connection: the relay reads nothing more from the old one, and the
\* Mac expects no more answers from it. A running loan stays good.
NewConnection(m) ==
  /\ Ordered /\ awake[m]
  /\ wire.up[m] # Empty \/ wire.down[m] # Empty
  /\ wire' = [d \in {"up", "down"} |-> [wire[d] EXCEPT ![m] = Empty]]
  /\ sent' = [sent EXCEPT ![m] = NoAnswerWanted]
  /\ UNCHANGED <<relay, awake, mine, good, known, number, even>>

\* The process dies and starts again, remembering nothing about the floor.
Die(m) ==
  /\ mine[m] # 0
  /\ mine' = [mine EXCEPT ![m] = 0] /\ good' = [good EXCEPT ![m] = 0]
  /\ known' = [known EXCEPT ![m] = 0]
  /\ sent' = [sent EXCEPT ![m] = NoAnswerWanted]
  /\ wire' = IF Ordered THEN [d \in {"up", "down"} |-> [wire[d] EXCEPT ![m] = Empty]]
                        ELSE wire
  /\ UNCHANGED <<relay, awake, number, even>>

-----------------------------------------------------------------------------
Next == \/ Tick \/ Restart
        \/ \E m \in Macs : \/ HearAsk(m) \/ HearYield(m) \/ HearHead(m)
                           \/ Ask(m) \/ HearLoan(m) \/ HearPlease(m)
                           \/ GiveUp(m) \/ SayHead(m)
                           \/ CloseLid(m) \/ OpenLid(m) \/ NewConnection(m) \/ Die(m)

Spec == Init /\ [][Next]_vars

OneVoice     == \A a, b \in Macs : Believes(a) /\ Believes(b) => a = b
BeliefIsTrue == \A m \in Macs : Believes(m) => holder = m /\ token = mine[m] /\ left > 0
NoOldNews    == [][head' >= head]_head

\* For the model checker.
Within   == token <= MaxToken
Symmetry == Permutations(Macs)

=============================================================================
