"""What a message between Cortex and its clients can be about.

A client is the desktop app, a browser or an editor. A name is in here if the daemon says
it or acts on it, and somebody at the other end does the same. The programs in TypeScript
compile against this list, so a name that goes or comes is noticed there before anybody
runs it.

A question carries a ``correlation_id``, and its answer has the same one. Everybody who is asked
answers. A client that has nothing to tell says so with an empty payload. Cortex has always
something to tell, and says ``ERROR`` if it could not find it out.
"""

from __future__ import annotations

from enum import Enum


class MessageType(str, Enum):  # noqa: UP042 — StrEnum is written differently into JSON schemas
    """``WSMessage.type``."""

    # -- coming and going --------------------------------------------------

    AUTH = "AUTH"
    """The first message of every client: ``Auth``. A number that it has made up, and the versions
    of the protocol it speaks. It does not say the key, because it cannot know yet who listens."""

    AUTH_PROOF = "AUTH_PROOF"
    """Whoever says this knows the key of this Mac. Cortex says it first: ``CortexProof``. If that
    is right the client answers alike: ``ClientProof``. If not, it has reached somebody else, and
    leaves without another word."""

    AUTH_OK = "AUTH_OK"
    """Both have proven it. From here on everything else is heard."""

    PROTOCOL_ERROR = "PROTOCOL_ERROR"
    """There is no version that both speak. The connection ends."""

    IDENTIFY = "IDENTIFY"
    """Who this is: ``Identify``. Cortex then says what concerns this client: its settings,
    the day, the suggestion, and every undo that waits for it."""

    ERROR = "ERROR"
    """The answer to a question that Cortex could not answer: ``{code, detail}``."""

    SHUTDOWN = "SHUTDOWN"
    """Quit Cortex. Whoever has been let in may ask for that, also before they have said who they
    are."""

    # -- what the surfaces draw --------------------------------------------

    DAY_VIEW = "DAY_VIEW"
    """Today, ready to draw: ``DayView``. After IDENTIFY, when something in it changes, and
    once a minute while the person works."""

    SUGGESTION_VIEW = "SUGGESTION_VIEW"
    """The one suggestion there is, in its present phase: ``SuggestionView``. After IDENTIFY
    if there is one, and after every step of its life."""

    REQUEST_DAYS = "REQUEST_DAYS"
    """The desktop asks for past days: ``DaysRequest``."""

    DAYS_VIEW = "DAYS_VIEW"
    """The answer: ``DaysView``."""

    REQUEST_SESSIONS = "REQUEST_SESSIONS"
    """The desktop asks what one day was made of: ``SessionsRequest``."""

    SESSIONS = "SESSIONS"
    """The answer: ``SessionsReply``."""

    REQUEST_VIEW = "REQUEST_VIEW"
    """A request to Claude that somebody reads, and how it stands: ``RequestView``. To the desktop
    alone, whoever has pressed "Ask Claude" and wherever."""

    REQUEST_WENT = "REQUEST_WENT"
    """The desktop asks what went to Claude in the last seven days, and may want it forgotten
    first: ``WentRequest``."""

    WENT_VIEW = "WENT_VIEW"
    """The answer: ``WentView``."""

    REQUEST_CLAUDE = "REQUEST_CLAUDE"
    """The desktop wants to know how it stands with Claude. A key that was missing is looked for once
    more, and nothing is sent to find out."""

    CLAUDE_VIEW = "CLAUDE_VIEW"
    """How it stands: ``ClaudeView``. Also without being asked, when something else is so. To the
    desktop alone."""

    PAGE_WATCH = "PAGE_WATCH"
    """Somebody looks at a page now, or does not any more: ``PageWatch``. While the day is seen, or
    what went to Claude, Cortex looks more often whether others can see it too. The three pages
    below are only told while they are seen."""

    FOCUS_VIEW = "FOCUS_VIEW"
    """The page "Focus and strain": ``FocusView``."""

    CAMERA_VIEW = "CAMERA_VIEW"
    """The page "Camera": ``CameraView``."""

    FACE = "FACE"
    """What the camera sees of somebody who has that page in front of them: ``Face``. Points, and no
    picture."""

    QUESTION_VIEW = "QUESTION_VIEW"
    """How the last half hour was: ``QuestionView``. A ``SaidAct`` answers it."""

    SPOKEN_VIEW = "SPOKEN_VIEW"
    """What the page "Interruptions" has besides the settings: ``SpokenView``."""

    MACS_VIEW = "MACS_VIEW"
    """The page "Your Macs": ``MacsView``. To the desktop alone, since the names of a
    person's Macs are nobody else's business."""

    # -- what somebody pressed ---------------------------------------------

    SUGGESTION_ACT = "SUGGESTION_ACT"
    """A button on the suggestion: ``SuggestionAct``. ``do`` names exactly what was on the
    screen, and is the only thing in the product that lets anything be changed. ``ask`` has the
    desktop show what Claude would get, and sends nothing."""

    REQUEST_ACT = "REQUEST_ACT"
    """A button on a request to Claude: ``RequestAct``. ``send`` names the very words that somebody has
    read, and nothing else lets them go. From the desktop alone."""

    PICK_UP_ACT = "PICK_UP_ACT"
    """Rows to go on with: ``PickUpAct``. It is the permission to open exactly these."""

    PAUSE_ACT = "PAUSE_ACT"
    """Quiet, or its end: ``PauseAct``."""

    SAID_ACT = "SAID_ACT"
    """How a stretch of the day was, in the person's word: ``SaidAct``. From the desktop."""

    SPEAK_ACT = "SPEAK_ACT"
    """Cortex may speak about something again: ``SpeakAct``. From the desktop."""

    GOAL_SET = "GOAL_SET"
    """What the person works on: ``GoalSet``."""

    SETTINGS_SYNC = "SETTINGS_SYNC"
    """To Cortex, from the desktop alone: ``SettingsAct``. To every client, after IDENTIFY
    and after every change: ``SettingsSync``, and to the desktop ``SettingsReport``."""

    # -- changes, and taking them back -------------------------------------

    INTERVENTION_APPLY = "INTERVENTION_APPLY"
    """Do this: ``InterventionApplyCommand``. To the one program that is to do it."""

    INTERVENTION_RESTORE = "INTERVENTION_RESTORE"
    """Take this back: ``InterventionRestoreCommand``. To whoever has made it, and again
    until it is answered."""

    INTERVENTION_RECEIPT = "INTERVENTION_RECEIPT"
    """What came of it: ``InterventionReceiptBatch``."""

    INTERVENTION_TRANSACTION_STATE = "INTERVENTION_TRANSACTION_STATE"
    """The reports have been written down: ``TransactionState``. In the state ``kept`` a
    change stays for good, and whoever made it can forget how to take it back."""

    INTERVENTION_RECEIPT_REJECTED = "INTERVENTION_RECEIPT_REJECTED"
    """The reports have not been taken: ``ReceiptRejected``."""

    # -- questions ---------------------------------------------------------

    CONTEXT_REQUEST = "CONTEXT_REQUEST"
    """What do you have in front of you? To an editor window or a browser, while the person
    works and wants suggestions."""

    CONTEXT_RESPONSE = "CONTEXT_RESPONSE"
    """The answer: ``{browser_context}``, or ``{editor_context, used_at_unix_ms}``."""

    WORKSPACE_REPORT = "WORKSPACE_REPORT"
    """What is open that could be gone on with elsewhere? The answer has the same name:
    ``WorkspaceReport``."""

    FORGET_EVERYTHING = "FORGET_EVERYTHING"
    """The person wants everything erased. A browser and an editor erase what they keep of it, and
    then answer by the same name: ``Forgotten``."""

    FORGET_DAYS = "FORGET_DAYS"
    """The same for what was on some days: ``ForgetDays``. Whoever is too old to know it does nothing,
    and is asked again once it is a newer one. By the name above it would erase everything."""

    FORGET_FOCUS = "FORGET_FOCUS"
    """The desktop wants everything forgotten that is known of focus and strain on this Mac: what
    was estimated, found and said, and what Cortex is silent about. The days stay. The answer comes
    by the same name: ``Forgotten``."""

    BREATHING_SCREEN = "BREATHING_SCREEN"
    """Open the breathing screen: ``BreathingScreen``, to the desktop. Its answer comes by
    the same name when the screen is closed: ``BreathingDone``."""

    # -- what a browser or an editor tells by itself ------------------------

    ACTIVITY_SYNC = "ACTIVITY_SYNC"
    """How far somebody is on the pages of the learning sites:
    ``{activities: [ActivitySummary]}``."""

    LEETCODE_CONTEXT_UPDATE = "LEETCODE_CONTEXT_UPDATE"
    """How somebody gets on with a problem: ``LeetCodeContext``."""

    IN_FRONT = "IN_FRONT"
    """Another place is in front in this program now: ``InFront``. From a browser the tab, from
    an editor the file, and from both an empty one when their window is behind another one.
    It is sent when that happens and never by the clock, at most once a second, and not from
    a private window. Whoever says this is not asked for it again and again."""

    STEP = "STEP"
    """A step of the work is over in the editor that has the keyboard: ``StepOver``."""

    # -- for the desktop ---------------------------------------------------

    RAISE_DASHBOARD = "RAISE_DASHBOARD"
    """Come to the front: ``{target}`` may name a page."""

    CONNECTED = "CONNECTED"
    """Which programs are connected: ``Connected``. After IDENTIFY, and whenever one comes or
    goes."""

    MAC_NEWS = "MAC_NEWS"
    """What macOS tells only an app: ``MacNews``. The desktop says that this Mac is about to fall
    asleep, and waits for the answer by the same name before it lets it."""

    CAMERA_ACT = "CAMERA_ACT"
    """Somebody wants something of the camera, or has had enough of it: ``CameraAct``."""

    LOOK_VIEW = "LOOK_VIEW"
    """How it stands with a look that was asked for: ``LookView``. When the camera has opened,
    and when it is over."""

    BREATH = "BREATH"
    """Somebody's own breath, five times a second: ``Breath``. The last one says that it is over."""

    STATE_WATCH = "STATE_WATCH"
    """Somebody looks at Diagnostics now, or does not any more: ``StateWatch``."""

    STATE_UPDATE = "STATE_UPDATE"
    """How Cortex is doing, only to windows that have asked for it: ``StateUpdatePayload``."""


__all__ = ["MessageType"]
