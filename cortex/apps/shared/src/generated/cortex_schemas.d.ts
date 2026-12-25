// Written by a program from the models in cortex/libs/schemas. Do not edit it:
//
//     python -m cortex.scripts.generate_ts_schemas

/**
 * Which command a receipt answers: one to do, one to take back an approval
 * that failed as a whole, or any other one to take back.
 */
export type ReceiptPhase = "apply" | "compensate" | "restore";
/**
 * What a participant says of its step.
 */
export type ReceiptStatus = "succeeded" | "failed" | "already_complete";
/**
 * Whether it looked afterwards, and found it so.
 */
export type VerificationStatus = "verified" | "failed" | "not_applicable";
/**
 * Whether a permission was used. The daemon writes it down as consumed
 * before it sends anything, so one that is not consumed never left.
 */
export type AuthorizationState = "issued" | "consumed" | "revoked" | "expired";
/**
 * Where a suggestion stands. ``countermand.coordinator`` says what each state means
 * and which may follow it. ``authorized`` and ``partial`` are only found in the histories
 * of versions up to 0.6.
 */
export type InterventionLifecycleState =
  | "proposed"
  | "delivered"
  | "authorized"
  | "applying"
  | "applied"
  | "partial"
  | "failed"
  | "restoring"
  | "restored"
  | "restore_failed"
  | "kept"
  | "abandoned";
/**
 * Where a suggestion stands. ``countermand.coordinator`` says what each state means
 * and which may follow it. ``authorized`` and ``partial`` are only found in the histories
 * of versions up to 0.6.
 */
export type InterventionLifecycleState1 =
  | "proposed"
  | "delivered"
  | "authorized"
  | "applying"
  | "applied"
  | "partial"
  | "failed"
  | "restoring"
  | "restored"
  | "restore_failed"
  | "kept"
  | "abandoned";
/**
 * What LeetCode says about a submission, in its words.
 */
export type SubmissionResult =
  | "Accepted"
  | "Wrong Answer"
  | "Runtime Error"
  | "Time Limit Exceeded"
  | "Memory Limit Exceeded"
  | "Output Limit Exceeded"
  | "Compile Error";
/**
 * What it is about; see ``MessageType``.
 */
export type MessageType =
  | "AUTH"
  | "AUTH_PROOF"
  | "AUTH_OK"
  | "PROTOCOL_ERROR"
  | "IDENTIFY"
  | "ERROR"
  | "SHUTDOWN"
  | "DAY_VIEW"
  | "SUGGESTION_VIEW"
  | "REQUEST_DAYS"
  | "DAYS_VIEW"
  | "REQUEST_SESSIONS"
  | "SESSIONS"
  | "REQUEST_VIEW"
  | "REQUEST_WENT"
  | "WENT_VIEW"
  | "REQUEST_CLAUDE"
  | "CLAUDE_VIEW"
  | "PAGE_WATCH"
  | "FOCUS_VIEW"
  | "CAMERA_VIEW"
  | "FACE"
  | "QUESTION_VIEW"
  | "SPOKEN_VIEW"
  | "MACS_VIEW"
  | "SUGGESTION_ACT"
  | "REQUEST_ACT"
  | "PICK_UP_ACT"
  | "PAUSE_ACT"
  | "SAID_ACT"
  | "SPEAK_ACT"
  | "GOAL_SET"
  | "SETTINGS_SYNC"
  | "INTERVENTION_APPLY"
  | "INTERVENTION_RESTORE"
  | "INTERVENTION_RECEIPT"
  | "INTERVENTION_TRANSACTION_STATE"
  | "INTERVENTION_RECEIPT_REJECTED"
  | "CONTEXT_REQUEST"
  | "CONTEXT_RESPONSE"
  | "WORKSPACE_REPORT"
  | "FORGET_EVERYTHING"
  | "FORGET_DAYS"
  | "FORGET_FOCUS"
  | "BREATHING_SCREEN"
  | "ACTIVITY_SYNC"
  | "LEETCODE_CONTEXT_UPDATE"
  | "IN_FRONT"
  | "STEP"
  | "RAISE_DASHBOARD"
  | "CONNECTED"
  | "MAC_NEWS"
  | "CAMERA_ACT"
  | "LOOK_VIEW"
  | "BREATH"
  | "STATE_WATCH"
  | "STATE_UPDATE";

/**
 * Permission to make exactly these steps, once, and soon.
 */
export interface ActionAuthorization {
  authorization_id?: string;
  authorization_request_id: string;
  intervention_id: string;
  manifest_sha256: string;
  /**
   * @minItems 1
   * @maxItems 32
   */
  authorized_action_ids: [string, ...string[]];
  consent_revision: number;
  authorization_kind: "user_confirmed" | "research_autonomous";
  source_surface: "browser" | "vscode" | "desktop" | "http" | "daemon";
  source_client_id?: string | null;
  requester_boot_id: string;
  issued_at_unix_ms: number;
  issued_at_mono_ns: number;
  expires_at_unix_ms: number;
  ttl_ms: number;
  boot_id: string;
  nonce?: string;
}
/**
 * Everything one suggestion could change, named by its own digest.
 */
export interface ActionManifest {
  schema_version?: "1";
  intervention_id: string;
  canonical_json: string;
  manifest_sha256: string;
  action_count: number;
  created_at_unix_ms: number;
  created_at_mono_ns: number;
  expires_at_unix_ms: number;
  ttl_ms: number;
  boot_id: string;
}
/**
 * The object that :attr:`ActionManifest.canonical_json` encodes.
 */
export interface ActionManifestBody {
  schema_version?: "1";
  intervention_id: string;
  /**
   * @maxItems 32
   */
  actions?: ManifestAction[];
}
/**
 * One exact change, and the kind of program that makes it.
 *
 * The parameters are a JSON *string*, not a dictionary. A dictionary could be
 * changed after the digest of the manifest was checked.
 */
export interface ManifestAction {
  action_id: string;
  ordinal: number;
  executor: "browser" | "editor" | "terminal" | "desktop" | "daemon";
  capability: string;
  parameters_json?: string;
  reverse_capability?: string | null;
  workspace_mutation?: boolean;
  required_consent_level: number;
  source: "planner_command" | "suggested_action" | "system";
}
/**
 * What a participant did about one step, and what it saw afterwards.
 */
export interface ActionReceipt {
  receipt_id?: string;
  intervention_id: string;
  authorization_id: string;
  manifest_sha256: string;
  action_id: string;
  phase: ReceiptPhase;
  attempt?: number;
  idempotency_key: string;
  status: ReceiptStatus;
  started_at_unix_ms: number;
  ended_at_unix_ms: number;
  started_at_mono_ns: number;
  ended_at_mono_ns: number;
  duration_ms: number;
  boot_id: string;
  inverse_payload_json?: string | null;
  verification: VerificationStatus;
  verification_detail?: string;
  after_fingerprint?: string | null;
  error_code?: string | null;
  error_message?: string | null;
  retryable?: boolean;
  source_client_type?: string | null;
  source_client_id?: string | null;
  /**
   * How taking a step back ended: undone; gone already; left, because the person has used it since; or nothing, because there was nothing to take back.
   */
  disposition?: ("undone" | "gone" | "left" | "nothing") | null;
}
/**
 * One page, however often somebody was on it.
 */
export interface ActivitySummary {
  /**
   * Canonical URL identifier
   */
  content_id: string;
  /**
   * Platform name (youtube, bilibili, leetcode, etc.)
   */
  platform: string;
  /**
   * Content type: video, article, code_problem, documentation, course_lecture, notebook, pdf, slides, general
   */
  content_type: string;
  /**
   * Page/video title
   */
  title: string;
  /**
   * Full URL for navigation
   */
  url: string;
  /**
   * Human-readable position, e.g. "32:48 / 1:15:22" or "65% read"
   */
  position_description?: string;
  /**
   * Total accumulated dwell time in seconds
   */
  duration_spent_s?: number;
  /**
   * Epoch milliseconds of last visit
   */
  last_visited: number;
  /**
   * Completion percentage
   */
  completion_pct?: number;
}
/**
 * A Mac that knows the code and waits for a yes.
 */
export interface ArrivalView {
  label: string;
  model: string;
}
/**
 * The first word of a client, ``AUTH``. An old one says its key here, which nobody looks at:
 * it offers no version that is still spoken.
 */
export interface Auth {
  /**
   * Those it speaks, like '3.0'
   *
   * @maxItems 8
   */
  supported_protocol_versions?:
    | []
    | [string]
    | [string, string]
    | [string, string, string]
    | [string, string, string, string]
    | [string, string, string, string, string]
    | [string, string, string, string, string, string]
    | [string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string];
  /**
   * 32 random bytes. Another number every time
   */
  nonce?: string | null;
}
/**
 * Why a press changed nothing.
 */
export interface AuthorizationDenied {
  authorization_request_id: string;
  intervention_id: string;
  manifest_sha256?: string | null;
  reason_code:
    | "unknown_intervention"
    | "manifest_mismatch"
    | "action_mismatch"
    | "consent_denied"
    | "consent_changed"
    | "execution_mode_denied"
    | "transaction_closed"
    | "invalid_request"
    | "no_executor";
  detail?: string;
}
/**
 * A permission, and when it was used.
 */
export interface AuthorizationLedgerEntry {
  authorization: ActionAuthorization;
  state?: AuthorizationState;
  consumed_at_unix_ms?: number | null;
  consumed_at_mono_ns?: number | null;
  state_reason?: string | null;
}
/**
 * The open tabs. A tab is known by its title and its site, never by what it says.
 */
export interface BrowserContext {
  /**
   * Title of the tab in front
   */
  active_tab_title: string;
  /**
   * Site of the tab in front
   */
  active_tab_url: string;
  /**
   * Every open tab
   */
  all_tabs?: TabInfo[];
}
/**
 * Information about a browser tab.
 */
export interface TabInfo {
  /**
   * Chrome runtime tab ID for action targeting
   */
  tab_id?: number;
  /**
   * First 16 hex digits of the SHA-256 of the page's address without its #part. The browser's number for a tab may belong to another page later; this tells.
   */
  page?: string;
  /**
   * Tab title
   */
  title: string;
  /**
   * Tab URL
   */
  url: string;
  /**
   * Classified tab type
   */
  tab_type?:
    | "documentation"
    | "ai_assistant"
    | "reference"
    | "paper"
    | "pdf"
    | "stackoverflow"
    | "search"
    | "code_host"
    | "learning_platform"
    | "video_platform"
    | "communication"
    | "goal_relevant"
    | "educational"
    | "video"
    | "entertainment"
    | "distraction"
    | "social"
    | "other";
  /**
   * Whether this is the active tab
   */
  is_active?: boolean;
  /**
   * Seconds since this tab was last the active tab (None if unknown).
   */
  last_activated_ago_seconds?: number | null;
}
export interface CameraChoice {
  id: string;
  name: string;
  chosen?: boolean;
}
/**
 * The page 'Camera'. Goes to the desktop app alone, while it is seen.
 */
export interface CameraView {
  rev: number;
  /**
   * 'The camera is open.'
   */
  title: string;
  text?: string;
  /**
   * Then the points of the face are drawn, see Face.
   */
  open?: boolean;
  /**
   * Beside them.
   *
   * @maxItems 6
   */
  seen?:
    | []
    | [SeenRow]
    | [SeenRow, SeenRow]
    | [SeenRow, SeenRow, SeenRow]
    | [SeenRow, SeenRow, SeenRow, SeenRow]
    | [SeenRow, SeenRow, SeenRow, SeenRow, SeenRow]
    | [SeenRow, SeenRow, SeenRow, SeenRow, SeenRow, SeenRow];
  look?: LookRow;
  /**
   * Somebody can ask for a look of a minute.
   */
  minute?: boolean;
  /**
   * Nothing before there is enough to draw.
   */
  today?: SeenDay | null;
}
/**
 * One thing that the camera tells of somebody at this moment.
 */
export interface SeenRow {
  /**
   * 'Pulse'.
   */
  name: string;
  /**
   * '72 a minute'.
   */
  said: string;
}
/**
 * What there is to say beside the switches of the camera.
 */
export interface LookRow {
  /**
   * There is a camera. Without one there is nothing to switch on.
   */
  there?: boolean;
  /**
   * 'macOS will ask you first.', or when it last looked.
   */
  note?: string;
  /**
   * Set if macOS forbids it: the button that opens its settings.
   */
  allow?: string;
  /**
   * Only if there is a choice. The one of this Mac comes first. While none is chosen, none is used.
   */
  cameras?: CameraChoice[];
}
/**
 * Today, as the camera has seen it: a few lines over the same hours.
 */
export interface SeenDay {
  /**
   * Unix milliseconds, as is the end.
   */
  start: number;
  end: number;
  ticks?: Tick[];
  /**
   * The moment of the first height of each line.
   */
  first: number;
  /**
   * @maxItems 3
   */
  curves: [] | [Curve] | [Curve, Curve] | [Curve, Curve, Curve];
  /**
   * What the thin line is.
   */
  note: string;
}
/**
 * A labelled hour.
 */
export interface Tick {
  at: number;
  label: string;
}
/**
 * What the camera has read of one thing, all through today.
 */
export interface Curve {
  /**
   * 'Pulse'.
   */
  name: string;
  /**
   * '64 to 81 a minute, usually 70'.
   */
  said: string;
  /**
   * How high the thin line lies, in hundredths of the room. It is what is usual for this person, or the middle of today as long as nobody knows that.
   */
  usual: number;
  /**
   * The line, every five minutes. Nothing where nobody could tell.
   */
  heights: (number | null)[];
}
/**
 * Something the person can press, and what it asks for.
 */
export interface Choice {
  act: "do" | "undo" | "ask" | "not_now" | "why" | "close" | "breathe";
  label: string;
  /**
   * Drawn with the highlighter: it can still be undone.
   */
  marked?: boolean;
}
/**
 * How it stands with Claude, for its page in Settings while it is switched on. Goes to the
 * desktop app alone: when it asks, and by itself when something else is to be said.
 */
export interface ClaudeView {
  /**
   * As in Chosen. The window may have chosen another way meanwhile.
   */
  through: string;
  /**
   * 'ready', or why it cannot be asked now, as `llm_engine/client.py` explains it
   */
  state: string;
  /**
   * What came of the last request, or of the question about a new key: 'works', or a reason from there. Empty as long as nobody was asked
   */
  came?: string;
  /**
   * 'Claude is asked when you want it.'
   */
  title: string;
  text: string;
  /**
   * 'In any 24 hours. $0.42 was spent.'
   */
  limit: string;
}
/**
 * ``AUTH_PROOF``, from the client: it knows the key as well.
 */
export interface ClientProof {
  proof: string;
}
/**
 * ``AUTH_PROOF``, from Cortex: it knows the key.
 */
export interface CortexProof {
  /**
   * What is spoken from here on
   */
  selected_protocol_version: string;
  /**
   * The number of Cortex, for the proof of the client
   */
  nonce: string;
  /**
   * For how long it has listened there. Whoever called before that has reached somebody else
   */
  listening_ms: number;
  proof: string;
}
/**
 * Today: the first thing on every surface.
 */
export interface DayView {
  /**
   * A surface ignores an older document.
   */
  rev: number;
  /**
   * The goal in the person's own words, or a short sentence.
   */
  title: string;
  title_is_goal?: boolean;
  /**
   * The title is a question, and a press on it writes the goal.
   */
  asks?: boolean;
  detail?: string;
  /**
   * What the day was like, in facts. A sentence each, shown under the line.
   *
   * @maxItems 2
   */
  told?: [] | [string] | [string, string];
  /**
   * Offered when the day has ended: a row like those to pick up, with a place such as 'parser.py, line 88'. Once it was pressed, its note says that tomorrow begins there.
   */
  begin?: PickUp | null;
  /**
   * ISO date of the day that somebody is at. Whoever works past four in the morning is still at the one before.
   */
  day: string;
  /**
   * Unix ms. From then on this day is over, unless Cortex has told another document. It always says so. Without it, the date tells.
   */
  until?: number | null;
  /**
   * 'Tuesday 22 December'.
   */
  date: string;
  /**
   * How this Mac writes the hours: '14:20', or else '2:20 pm'.
   */
  hours24?: boolean;
  table: Timetable;
  /**
   * @maxItems 6
   */
  pick_up?:
    | []
    | [PickUp]
    | [PickUp, PickUp]
    | [PickUp, PickUp, PickUp]
    | [PickUp, PickUp, PickUp, PickUp]
    | [PickUp, PickUp, PickUp, PickUp, PickUp]
    | [PickUp, PickUp, PickUp, PickUp, PickUp, PickUp];
  /**
   * Set to a Mac's label if all rows can be opened here at once.
   */
  continue_from?: string | null;
  /**
   * @maxItems 7
   */
  week?:
    | []
    | [PastDay]
    | [PastDay, PastDay]
    | [PastDay, PastDay, PastDay]
    | [PastDay, PastDay, PastDay, PastDay]
    | [PastDay, PastDay, PastDay, PastDay, PastDay]
    | [PastDay, PastDay, PastDay, PastDay, PastDay, PastDay]
    | [PastDay, PastDay, PastDay, PastDay, PastDay, PastDay, PastDay];
  quieted?: Quieted | null;
  /**
   * Others may see the screen. Nothing private is in here then; do not go on showing what was known before, nor the suggestion.
   */
  hide_words?: boolean;
  /**
   * @maxItems 12
   */
  recent_goals?:
    | []
    | [string]
    | [string, string]
    | [string, string, string]
    | [string, string, string, string]
    | [string, string, string, string, string]
    | [string, string, string, string, string, string]
    | [string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string, string, string];
}
/**
 * Something to carry on with.
 */
export interface PickUp {
  /**
   * Names exactly what is shown; a changed row has a new id.
   */
  id: string;
  title: string;
  detail?: string;
  /**
   * Set if this browser can simply open it.
   */
  href?: string | null;
  /**
   * Why it cannot be opened here, if so.
   */
  note?: string | null;
}
/**
 * A day as lines: hours run across, Macs lie below one another.
 */
export interface Timetable {
  start: number;
  end: number;
  /**
   * Where the marker stands. Past days have none, and a day that was paused or ended stands still where that was.
   */
  now?: number | null;
  /**
   * When the pause is over, if that is on this day: '16:32'.
   */
  agreed?: Tick | null;
  ticks?: Tick[];
  lanes?: Lane[];
  /**
   * In order of time.
   */
  strokes?: Stroke[];
  /**
   * @maxItems 2
   */
  underlined?: [] | [Underline] | [Underline, Underline];
  marks?: Mark[];
  /**
   * The first that covers a moment is the one that is meant there.
   */
  parts?: Part[];
  /**
   * The same in one sentence, for those who listen.
   */
  spoken: string;
}
/**
 * One Mac: one ruled line.
 */
export interface Lane {
  /**
   * What the person calls this Mac. Never the computer's name.
   */
  label: string;
  /**
   * This very Mac.
   */
  here?: boolean;
}
/**
 * The person was at this Mac, from here to there.
 */
export interface Stroke {
  lane: number;
  /**
   * Unix milliseconds.
   */
  start: number;
  /**
   * Unix milliseconds.
   */
  end: number;
  /**
   * How much heavier than usual the line is, from 0 to 100, at even distances from its beginning to its end: there somebody was with one thing. 0 is usual, less than usual, and whatever nobody can tell. Nothing at all if it is 0 everywhere.
   */
  weight?: number[];
}
/**
 * A stretch that was hard going, marked below the line as with a pencil.
 */
export interface Underline {
  lane: number;
  start: number;
  end: number;
  /**
   * A fact: 'the same error for twenty-nine minutes'.
   */
  text: string;
}
/**
 * Cortex spoke at this moment.
 */
export interface Mark {
  lane: number;
  at: number;
  /**
   * 'Cortex spoke at 11:58.'
   */
  said?: string;
}
/**
 * A stretch of the day at this Mac, for a press on the line.
 */
export interface Part {
  start: number;
  end: number;
  /**
   * '9:14 to 10:08, with one thing.'
   */
  said: string;
  /**
   * There is something to say but the hours: the arrows stop here.
   */
  told?: boolean;
  /**
   * @maxItems 2
   */
  words?: [] | [Word] | [Word, Word];
}
/**
 * What the person can say about a stretch of their day. It has the last word.
 */
export interface Word {
  word: "hard" | "usual" | "easy" | "not one thing";
  /**
   * 'It wasn’t'.
   */
  label: string;
}
/**
 * One line of the week, or of the list of days.
 */
export interface PastDay {
  /**
   * ISO date, local to this Mac.
   */
  date: string;
  /**
   * 'Wednesday', or 'Today'.
   */
  label: string;
  /**
   * '16 Dec'.
   */
  detail?: string;
  /**
   * '5 h 10'.
   */
  total: string;
  table: Timetable;
}
/**
 * Cortex is paused, or keeps its suggestions to itself.
 */
export interface Quieted {
  kind: "quiet" | "pause" | "day";
  until?: number | null;
  /**
   * 'Paused until 16:32'.
   */
  title: string;
  /**
   * 'From Mac Studio, at 15:40.'
   */
  detail?: string;
  /**
   * Somebody has asked for this quiet, so they can end it: a PauseAct of the kind 'resume'. The quiet hours of their week, and a Mac that is out of touch, end by themselves.
   */
  by_hand?: boolean;
}
/**
 * Reply to a request for past days, the latest first.
 */
export interface DaysView {
  days?: PastDay[];
  /**
   * Ask again with this date for more.
   */
  before?: string | null;
}
/**
 * Code diagnostic (error, warning, info) from editor.
 */
export interface Diagnostic {
  /**
   * Diagnostic severity level
   */
  severity: "error" | "warning" | "info" | "hint";
  /**
   * Diagnostic message text
   */
  message: string;
  /**
   * Line number (1-indexed)
   */
  line: number;
  /**
   * Column number (0-indexed)
   */
  column?: number;
  /**
   * Source of diagnostic (e.g., 'typescript')
   */
  source?: string | null;
  /**
   * Diagnostic code (e.g., 'TS2322')
   */
  code?: string | null;
}
/**
 * Context from VS Code or other editor.
 */
export interface EditorContext {
  /**
   * Path to current file
   */
  file_path: string;
  /**
   * Start and end lines of visible range
   *
   * @minItems 2
   * @maxItems 2
   */
  visible_range: [number, number];
  /**
   * Current function/class/symbol name
   */
  symbol_at_cursor?: string | null;
  /**
   * Errors/warnings in current file
   */
  diagnostics?: Diagnostic[];
  /**
   * Code visible in viewport
   */
  visible_code?: string;
}
/**
 * Who was handed each step of a command.
 *
 * Every connected surface can see the ids of a transaction, so knowing them
 * proves nothing. A receipt counts only from the client written down here
 * before the command was sent.
 */
export interface ExecutorDispatchBinding {
  command_id: string;
  action_client_instance_ids: {
    [k: string]: string;
  };
  bound_at_unix_ms: number;
  bound_at_mono_ns: number;
  boot_id: string;
}
/**
 * The file that somebody has in front of them in an editor.
 */
export interface FileInFront {
  /**
   * 'github.com/owner/name'. Empty if it is in none
   */
  repository?: string;
  /**
   * Inside the repository, if there is one
   */
  path: string;
}
/**
 * The page 'Focus and strain'. Goes to the desktop app alone, while it is seen.
 */
export interface FocusView {
  rev: number;
  /**
   * Without it, there is nothing here but the first line.
   */
  on?: boolean;
  /**
   * 'With one thing since 14:20.'
   */
  title: string;
  text: string;
  /**
   * A day like most of theirs, as one line.
   */
  usual?: Timetable | null;
  usual_note?: string;
  /**
   * Which browser or editor does not say what is in it. Empty if the title says it.
   */
  silent?: string;
  /**
   * The button for that: 'Connect Chrome'. Without `silent` it belongs to the title: nothing can be told without it.
   */
  connect?: string;
  how?: HowRow | null;
  learned?: LearnedView | null;
}
/**
 * The row in which somebody can say how the last half hour was.
 */
export interface HowRow {
  /**
   * What it does, or 'Hard going, you said at 14:32. Holds until about 16:30.'
   */
  text: string;
  /**
   * What they can say.
   *
   * @maxItems 3
   */
  answers?: [] | [Word] | [Word, Word] | [Word, Word, Word];
  /**
   * What they have said, instead of the answers. Its label takes it back.
   */
  said?: Word | null;
}
/**
 * What can be told from their own answers, and how often that would have been right.
 */
export interface LearnedView {
  /**
   * 'It can’t tell yet.'
   */
  title: string;
  text: string;
}
/**
 * What ``FORGET_DAYS`` is about.
 */
export interface ForgetDays {
  /**
   * From when, until when, for each of them. Unix milliseconds
   */
  between: [number, number][];
}
/**
 * The answer to ``FORGET_EVERYTHING``, ``FORGET_DAYS`` and ``FORGET_FOCUS``.
 */
export interface Forgotten {
  /**
   * Nothing of it is kept here any more
   */
  forgotten: boolean;
}
/**
 * The key of this Mac, which an extension cannot read by itself. One of version 0.6 asks for it
 * by another name and gets none, because it would show it to whoever listens where Cortex does.
 */
export interface GetKeyMessage {
  command: "get_key";
}
export interface GetKeyResponse {
  command: "get_key";
  status: "ok";
  key: string;
}
export interface GoalSet {
  /**
   * In their own words. Empty: no goal
   */
  title: string;
}
/**
 * Who a client is.
 */
export interface Identify {
  client_type: "desktop" | "chrome" | "edge" | "vscode";
  /**
   * Names this browser profile or editor window, also after a restart
   */
  client_instance_id: string;
  /**
   * Which one of its kind it is, as it calls itself, if there are several: 'Cursor', 'VSCodium'
   */
  program?: string | null;
}
/**
 * ``IN_FRONT``: what is in front of somebody from now on, in this browser or editor.
 *
 * It is said when that changes, and never by the clock. With nothing in it the window is
 * not in front any more, or shows something that is nobody's business.
 */
export interface InFront {
  /**
   * In a browser: what it says of each tab
   */
  tab?: TabInfo | null;
  /**
   * In an editor
   */
  file?: FileInFront | null;
}
/**
 * Make these changes. Sent only after the permission is on the disk, used.
 */
export interface InterventionApplyCommand {
  manifest: ActionManifest;
  authorization: ActionAuthorization;
  /**
   * @minItems 1
   * @maxItems 32
   */
  actions: [ManifestAction, ...ManifestAction[]];
}
/**
 * A person pressed the button, and this is exactly what it said.
 */
export interface InterventionAuthorizationRequest {
  authorization_request_id: string;
  intervention_id: string;
  manifest_sha256: string;
  /**
   * @minItems 1
   * @maxItems 32
   */
  approved_action_ids: [string, ...string[]];
  source_surface: "browser" | "vscode" | "desktop" | "http";
  requested_at_unix_ms: number;
  requested_at_mono_ns: number;
  boot_id: string;
}
/**
 * What a rule or a model proposes, in words and as steps.
 *
 * It is shown and carried out by nobody: a person agrees to the ``ActionManifest`` that is made
 * of its steps.
 */
export interface InterventionPlan {
  /**
   * Unique intervention identifier
   */
  intervention_id?: string;
  /**
   * Intervention severity level
   */
  level: "overlay_only" | "simplified_workspace" | "guided_mode";
  /**
   * 1-2 sentence summary of situation
   */
  situation_summary: string;
  /**
   * Headline for overlay (< 15 words)
   */
  headline: string;
  /**
   * The one thing to focus on
   */
  primary_focus: string;
  /**
   * 1-3 concrete next steps
   *
   * @minItems 1
   * @maxItems 3
   */
  micro_steps: [MicroStep] | [MicroStep, MicroStep] | [MicroStep, MicroStep, MicroStep];
  ui_plan: UIPlan;
  /**
   * Executable actions the user can approve
   */
  suggested_actions?: SuggestedAction[];
  /**
   * Why it is proposed: the facts that the rule went by
   */
  causal_explanation?: string;
  /**
   * Which of the steps are not offered, and why
   */
  plan_warnings?: string[];
  /**
   * Who has written it: {'source': 'rules', 'rule': 'adrift'}. It is for whoever looks for a mistake, and decides nothing
   */
  metadata?: {
    [k: string]: unknown;
  };
}
/**
 * What to do next, in a few words.
 */
export interface MicroStep {
  text: string;
}
/**
 * UI manipulation instructions
 */
export interface UIPlan {
  /**
   * Whether to dim background windows
   */
  dim_background?: boolean;
  /**
   * Whether to show intervention overlay
   */
  show_overlay?: boolean;
  /**
   * Whether to fold unrelated code in editor
   */
  fold_unrelated_code?: boolean;
  /**
   * Type of intervention
   */
  intervention_type?: "overlay_only" | "simplified_workspace" | "guided_mode";
  /**
   * Half-window of source lines to keep visible around cursor
   */
  max_visible_lines?: number;
}
/**
 * A proposed action; only the transaction manifest can make it executable.
 *
 * Two kinds name their object in ``metadata``. ``highlight_tab`` has ``tab_id``,
 * ``page`` (the first 16 hex digits of the SHA-256 of its address, made by the
 * browser), ``tab_title`` and ``site`` (``https://docs.example.org``).
 * ``open_workspace_file`` has ``repository`` (``github.com/owner/name``), ``path``
 * within it, and ``line`` counted from 1.
 */
export interface SuggestedAction {
  /**
   * Unique action identifier
   */
  action_id?: string;
  /**
   * Type of executable action
   */
  action_type:
    | "close_tab"
    | "group_tabs"
    | "bookmark_and_close"
    | "open_url"
    | "search_error"
    | "highlight_tab"
    | "save_session"
    | "copy_to_clipboard"
    | "start_timer"
    | "resume_last_active_file"
    | "open_workspace_file"
    | "prompt_micro_commit"
    | "suggest_movement_break"
    | "take_biology_break";
  /**
   * URL for open_url, the words of a search, session name, etc.
   */
  target?: string;
  /**
   * Human-readable button label
   */
  label: string;
  /**
   * Why this action helps
   */
  reason?: string;
  /**
   * How strongly recommended
   */
  category?: "recommended" | "optional" | "informational";
  /**
   * Presentation hint normalised from the transactional capability catalog; never execution authority
   */
  reversible?: boolean;
  /**
   * Groups related actions together
   */
  group_id?: string | null;
  /**
   * What names the object of the action, if the target does not
   */
  metadata?: {
    [k: string]: unknown;
  };
  /**
   * Optional curated intervention catalog identifier
   */
  catalog_id?: string | null;
}
/**
 * What one participant reports about one command.
 */
export interface InterventionReceiptBatch {
  intervention_id: string;
  manifest_sha256: string;
  authorization_id: string;
  /**
   * @minItems 1
   * @maxItems 96
   */
  receipts: [ActionReceipt, ...ActionReceipt[]];
}
/**
 * Take these steps back. It never allows anything new.
 */
export interface InterventionRestoreCommand {
  restore_id?: string;
  intervention_id: string;
  manifest_sha256: string;
  /**
   * user_undo: a person wants it back; system_cancelled: the consent for it was withdrawn; partial_compensation: the approval failed as a whole. The others are only found in rows of versions up to 0.6.
   */
  reason:
    | "user_undo"
    | "dismissed"
    | "snoozed"
    | "timed_out"
    | "natural_recovery"
    | "system_cancelled"
    | "partial_compensation"
    | "startup_recovery"
    | "emergency_restore";
  /**
   * When somebody wanted it back, by the clock of this Mac.
   */
  requested_at_unix_ms: number;
  requested_at_mono_ns: number;
  boot_id: string;
  /**
   * @maxItems 32
   */
  actions?: RestoreAction[];
}
/**
 * One step to take back, and who made it.
 *
 * How to undo it is known to the participant alone. ``inverse_payload_json``
 * repeats what its receipt said, for participants that keep no journal.
 */
export interface RestoreAction {
  action_id: string;
  executor: "browser" | "editor" | "terminal" | "desktop" | "daemon";
  reverse_capability: string;
  inverse_payload_json: string;
  original_authorization_id: string;
  inverse_receipt_id?: string | null;
  owner_client_instance_id: string;
}
/**
 * Everything that was ever agreed, sent and heard about one suggestion.
 */
export interface InterventionTransaction {
  intervention_id: string;
  manifest: ActionManifest;
  state?: InterventionLifecycleState;
  revision?: number;
  authorizations?: AuthorizationLedgerEntry[];
  receipts?: ActionReceipt[];
  /**
   * From which receipts versions up to 0.6 learned something. Nobody reads it.
   */
  consent_evidence_receipt_ids?: string[];
  transitions?: LifecycleTransition[];
  dispatch_history?: ExecutorDispatchBinding[];
  active_restore?: InterventionRestoreCommand | null;
  restore_history?: InterventionRestoreCommand[];
  created_at_unix_ms: number;
  updated_at_unix_ms: number;
  /**
   * Until when somebody can agree to it, or, once it is done, take it back with one press, by the clock as it is set at the moment. It is filled in for whoever asks, and never stored.
   */
  open_until_unix_ms?: number | null;
}
/**
 * One move from state to state, and why.
 */
export interface LifecycleTransition {
  from_state: InterventionLifecycleState1 | null;
  to_state: InterventionLifecycleState1;
  reason: string;
  at_unix_ms: number;
  at_mono_ns: number;
  boot_id: string;
}
/**
 * All transactions the daemon remembers, by intervention.
 */
export interface InterventionTransactionJournal {
  schema_version?: "1";
  transactions?: {
    [k: string]: InterventionTransaction;
  };
  /**
   * How many more there are that contradict themselves, or were altered.
   */
  set_aside?: number;
}
/**
 * The code to type in on the other Mac.
 */
export interface InvitationView {
  code: string;
  until: number;
}
/**
 * Start Cortex, unless it runs.
 */
export interface LaunchMessage {
  command: "launch";
}
export interface LaunchResponse {
  command: "launch";
  status: "launched" | "already_running" | "timeout" | "error";
  error?: string | null;
}
/**
 * One attempt at a problem, from opening it to leaving it.
 *
 * Only what the page says after "Submit" is in here. The code never leaves it, and nobody
 * counts how it is written.
 */
export interface LeetCodeContext {
  /**
   * Its name in the address
   */
  problem_id?: string | null;
  /**
   * Problem title
   */
  title?: string;
  /**
   * Topics LeetCode files it under
   */
  tags?: string[];
  /**
   * Submissions in this attempt that gave a wrong answer or an error
   */
  wrong_answer_count?: number;
  /**
   * What was said about the last one
   */
  last_submission_result?: SubmissionResult | null;
  /**
   * Whether one was accepted
   */
  accepted?: boolean;
}
/**
 * What there is to say beside the switches of the camera.
 */
export interface LookRow1 {
  /**
   * There is a camera. Without one there is nothing to switch on.
   */
  there?: boolean;
  /**
   * 'macOS will ask you first.', or when it last looked.
   */
  note?: string;
  /**
   * Set if macOS forbids it: the button that opens its settings.
   */
  allow?: string;
  /**
   * Only if there is a choice. The one of this Mac comes first. While none is chosen, none is used.
   */
  cameras?: CameraChoice[];
}
export interface MacView {
  id: string;
  label: string;
  /**
   * 'Last here at 14:02'.
   */
  line: string;
  here?: boolean;
  /**
   * The person is at this one, as far as anybody knows. One is.
   */
  in_use?: boolean;
  connected?: boolean;
  /**
   * Was unlinked here, and the relay does not know yet.
   */
  unlinking?: boolean;
}
/**
 * The page 'Your Macs'. Goes to the desktop app alone.
 */
export interface MacsView {
  rev: number;
  state: "alone" | "inviting" | "joining" | "connecting" | "connected" | "apart";
  /**
   * What somebody comes to find out: how they are linked, or what is wrong.
   */
  title: string;
  detail?: string;
  macs?: MacView[];
  invitation?: InvitationView | null;
  arrival?: ArrivalView | null;
  trouble?: TroubleView | null;
  shares_day?: boolean;
  shares_goals?: boolean;
  shares_workspace?: boolean;
  /**
   * May still speak when the others cannot be reached.
   */
  speaks_apart?: boolean;
  relay?: string;
}
export interface TroubleView {
  title: string;
  text: string;
  /**
   * 'door_key' asks for the relay's new key and tries again.
   */
  act?: ("link_again" | "leave" | "check_clock" | "update" | "retry" | "door_key") | null;
  label?: string | null;
}
export interface NativeErrorResponse {
  command: "error";
  status?: "error";
  request_command?: string | null;
  error: string;
  detail?: string | null;
}
/**
 * Where the cursor stood.
 */
export interface OpenFile {
  /**
   * 'github.com/owner/name', never a path.
   */
  repository: string;
  /**
   * Relative to the repository.
   */
  path: string;
  line: number;
  branch?: string;
}
/**
 * A page the person had open and was not done with.
 */
export interface OpenPage {
  url: string;
  title: string;
  /**
   * 'page 8 of 24'.
   */
  detail?: string;
  seen: number;
}
/**
 * A person asked for quiet, or for its end.
 */
export interface PauseAct {
  kind: "quiet" | "pause" | "day" | "resume";
  minutes?: number | null;
}
/**
 * A person chose rows to carry on with here.
 */
export interface PickUpAct {
  /**
   * @minItems 1
   * @maxItems 6
   */
  ids:
    | [string]
    | [string, string]
    | [string, string, string]
    | [string, string, string, string]
    | [string, string, string, string, string]
    | [string, string, string, string, string, string];
  /**
   * Not now: it is to be the first thing tomorrow. For `begin`.
   */
  tomorrow?: boolean;
  request_id: string;
}
/**
 * Why the two do not understand each other. The connection ends.
 */
export interface ProtocolErrorPayload {
  code: "unsupported_protocol" | "malformed_protocol";
  offered_protocol_versions?: string[];
  supported_protocol_versions?: string[];
}
/**
 * 'How was the last half hour?' A small window asks it a few times a day, if somebody has switched
 * that on. Goes to the desktop app alone.
 */
export interface QuestionView {
  rev: number;
  /**
   * Empty: nobody is asked any more, and the window goes.
   */
  id: string;
  title?: string;
  /**
   * What it is for. Only the first time.
   */
  text?: string;
  /**
   * @maxItems 3
   */
  answers?: [] | [Word] | [Word, Word] | [Word, Word, Word];
  /**
   * It is about this time, and so is the answer.
   */
  start?: number;
  end?: number;
  /**
   * The window goes by itself then.
   */
  ends?: number | null;
}
/**
 * Bring the desktop app to the front.
 */
export interface RaiseDashboardMessage {
  command: "raise_dashboard";
  /**
   * The page to show
   */
  target: string;
}
export interface RaiseDashboardResponse {
  command: "raise_dashboard";
  status: "ok";
  http_status: number;
}
/**
 * Reports that were not taken.
 */
export interface ReceiptRejected {
  receipt_ids: string[];
  reason: string;
  /**
   * It makes no sense to send them again
   */
  final: boolean;
}
/**
 * One report, as it was written down.
 */
export interface ReceiptResult {
  receipt_id: string;
  action_id: string;
  status: string;
  detail?: string;
}
/**
 * A person pressed something on a request to Claude, or wants to read an example.
 */
export interface RequestAct {
  /**
   * 'show' makes a new one in the place of the one that stood there.
   */
  act: "show" | "send" | "go ahead" | "close";
  /**
   * As in RequestView: its place.
   */
  about?: string;
  /**
   * For 'send' and 'go ahead': the very one that they have read.
   */
  id?: string;
}
/**
 * One request to Claude, from before it goes until something has come of it. Goes to the
 * desktop app alone: every word of it is somebody's own business.
 */
export interface RequestView {
  rev: number;
  /**
   * Sends exactly these words, once. Empty until there are any.
   */
  id?: string;
  /**
   * The suggestion it is about. Empty: it is an example, and never goes. Somebody reads what would go from now on without being shown first, and says 'Go ahead' to that.
   */
  about?: string;
  phase: "preparing" | "shown" | "over" | "sending" | "failed" | "nothing" | "gone";
  title: string;
  text?: string;
  /**
   * All that is said about the person and their work, letter for letter.
   */
  words?: string;
  /**
   * Whether the switch for the code in sight stands above the words, and what it says if that is not the usual: 'There is none now.' None: no code belongs to it, or nothing can be changed any more.
   */
  code?: string | null;
  /**
   * 'One secret was taken out.'
   */
  secret?: string;
  /**
   * Under the words, in one line, as long as it may go: 'Anthropic deletes it within 30 days. It can cost five cents at most.'
   */
  keeps?: string;
  /**
   * The address where they say how long they keep it.
   */
  rules?: string;
  /**
   * With an example: when such a one stays here although it might go.
   */
  holds?: string;
  /**
   * The button that sends it, or says 'Go ahead'. None if empty.
   */
  send?: string;
  /**
   * The button that makes a new one: 'Show it anew'.
   */
  again?: string;
  /**
   * Beside the buttons: why it cannot be sent.
   */
  note?: string;
}
/**
 * A person said how a stretch of their day was, or took that back.
 */
export interface SaidAct {
  word: "hard" | "usual" | "easy" | "not one thing";
  /**
   * Together with `end`. Without both it is about the last half hour.
   */
  start?: number | null;
  end?: number | null;
  take_back?: boolean;
}
/**
 * What of the settings concerns every client.
 */
export interface SettingsSync {
  execution_mode: "suggest_only" | "authorized";
  /**
   * No permission given under an earlier revision is good any more
   */
  minimum_consent_revision: number;
  /**
   * Whether Cortex draws new tabs. Null until somebody has chosen
   */
  new_tab_page?: boolean | null;
}
/**
 * Cortex has stopped speaking about something, because nobody took it up.
 */
export interface Silence {
  /**
   * The rule's name, or 'break'.
   */
  reason: string;
  /**
   * 'Silent until Monday.'
   */
  line: string;
  /**
   * 'Speak again'.
   */
  label: string;
}
/**
 * Cortex may speak about something again, although it was silent about it.
 */
export interface SpeakAct {
  reason: string;
}
/**
 * For the page 'Interruptions'. Goes to the desktop app alone, while it is seen.
 */
export interface SpokenView {
  rev: number;
  /**
   * What came of the last four weeks. Empty until there is something.
   */
  text?: string;
  /**
   * @maxItems 8
   */
  silent?:
    | []
    | [Silence]
    | [Silence, Silence]
    | [Silence, Silence, Silence]
    | [Silence, Silence, Silence, Silence]
    | [Silence, Silence, Silence, Silence, Silence]
    | [Silence, Silence, Silence, Silence, Silence, Silence]
    | [Silence, Silence, Silence, Silence, Silence, Silence, Silence]
    | [Silence, Silence, Silence, Silence, Silence, Silence, Silence, Silence];
}
/**
 * ``STEP``: a step of the work is over in the editor that has the keyboard.
 *
 * Somebody has saved a file themselves, or something they had started has ended, well or
 * not. An editor says so in that moment and never later, at most once a second, and does
 * not mention which file or which command it was.
 */
export interface StepOver {
  what: "saved" | "ended" | "failed";
}
/**
 * One change: a stop on the line.
 */
export interface StepView {
  id: string;
  /**
   * 'Open re.match in the Python docs', later 're.match in the Python docs'.
   */
  text: string;
  /**
   * 'docs.python.org', 'VS Code'. Once it is over, what became of it: 'closed again'.
   */
  where: string;
  state: "proposed" | "working" | "done" | "undone" | "yours" | "failed" | "unsure";
}
export interface StopMessage {
  command: "stop";
}
export interface StopResponse {
  command: "stop";
  status: "stopped" | "error";
  error?: string | null;
}
/**
 * A person pressed something on a suggestion.
 */
export interface SuggestionAct {
  id: string;
  act: "do" | "undo" | "ask" | "not_now" | "why" | "close" | "breathe";
  manifest_sha256?: string | null;
  step_ids?: string[];
  /**
   * The same press twice has the same id.
   */
  request_id: string;
}
/**
 * The one suggestion there is, in every phase of its life.
 */
export interface SuggestionView {
  /**
   * Puts all these documents in one order, whatever they are about.
   */
  rev: number;
  id: string;
  /**
   * What 'do' agrees to, exactly. Sent back with the click.
   */
  manifest_sha256?: string | null;
  /**
   * The steps 'do' covers.
   */
  step_ids?: string[];
  phase: "proposed" | "working" | "done" | "undoing" | "undone" | "nothing" | "unsure" | "gone";
  title: string;
  text?: string;
  steps?: StepView[];
  main?: Choice | null;
  /**
   * Beside the button: 'until 15:32'.
   */
  note?: string;
  /**
   * @maxItems 3
   */
  asides?: [] | [Choice] | [Choice, Choice] | [Choice, Choice, Choice];
  /**
   * Shown on request, one fact per line.
   */
  why?: string[];
  /**
   * The surface puts it away at this time.
   */
  ends?: number | null;
}
/**
 * What somebody has in front of them, as far as programs have told.
 */
export interface TaskContext {
  /**
   * The program that has the keyboard
   */
  active_app: "vscode" | "chrome" | "other";
  /**
   * What they said they are working on
   */
  goal?: string;
  /**
   * The file in front of the editor, if it answered
   */
  editor_context?: EditorContext | null;
  /**
   * The tabs of the browser, if it answered
   */
  browser_context?: BrowserContext | null;
}
/**
 * Where a suggestion stands, to whoever carries it out.
 */
export interface TransactionState {
  intervention_id: string;
  manifest_sha256: string;
  /**
   * 'kept': it stays for good, and can be forgotten
   */
  state: string;
  /**
   * The command that the reports answer. Missing if there are none
   */
  authorization_id?: string | null;
  receipt_results?: ReceiptResult[];
}
/**
 * UI manipulation plan from LLM.
 */
export interface UIPlan1 {
  /**
   * Whether to dim background windows
   */
  dim_background?: boolean;
  /**
   * Whether to show intervention overlay
   */
  show_overlay?: boolean;
  /**
   * Whether to fold unrelated code in editor
   */
  fold_unrelated_code?: boolean;
  /**
   * Type of intervention
   */
  intervention_type?: "overlay_only" | "simplified_workspace" | "guided_mode";
  /**
   * Half-window of source lines to keep visible around cursor
   */
  max_visible_lines?: number;
}
/**
 * Common to all documents.
 */
export interface View {}
/**
 * One message. ``type`` says what it is about, and ``payload`` what it says.
 */
export interface WSMessage {
  type: MessageType;
  /**
   * Message-specific JSON-serialisable payload.
   */
  payload?: {
    [k: string]: unknown;
  };
  /**
   * The version of the protocol that both have agreed on.
   */
  protocol_version?: string;
  /**
   * Globally unique event identity used for idempotency.
   */
  event_id?: string;
  /**
   * UTC Unix epoch milliseconds for persistence and display.
   */
  sent_at_unix_ms?: number;
  /**
   * Producer-local monotonic nanoseconds for elapsed ordering.
   */
  sent_at_mono_ns?: number;
  /**
   * Producer clock domain; monotonic values compare only within it.
   */
  boot_id?: string;
  /**
   * Counts what the sender has said. A lower number is an older message.
   */
  sequence?: number;
  /**
   * Names a question. Its answer has the same one.
   */
  correlation_id?: string | null;
  /**
   * Event ID or command ID that directly caused this event.
   */
  causation_id?: string | null;
  /**
   * If set, only clients whose ``client_type`` appears in this list receive the message. None = broadcast to all.
   */
  target_client_types?: string[] | null;
  /**
   * Producer's identity (``daemon``, ``chrome``, ``desktop``, ``vscode``). Receivers can route on this without parsing the payload.
   */
  source_client_type?: string | null;
}
/**
 * One request that has gone, or may have.
 */
export interface WentRow {
  id: string;
  /**
   * What had happened: 'The same error for eight minutes.'
   */
  title: string;
  /**
   * Where that was, when it went, and what became of it: 'parser.py, line 88. Today at 14:02. You opened it.'
   */
  line: string;
  words: string;
  /**
   * 'This came back, for less than one cent:', or why nothing did.
   */
  came: string;
  reply?: string;
}
/**
 * What went to Claude in the last seven days, the latest first. An answer to the desktop.
 */
export interface WentView {
  /**
   * 'Three requests in the last seven days.'
   */
  title: string;
  /**
   * Who got them, if it was the same for all.
   */
  text?: string;
  /**
   * @maxItems 50
   */
  rows?: WentRow[];
}
/**
 * What a browser or an editor has open that could be carried on elsewhere.
 */
export interface WorkspaceReport {
  /**
   * @maxItems 5
   */
  pages?:
    | []
    | [OpenPage]
    | [OpenPage, OpenPage]
    | [OpenPage, OpenPage, OpenPage]
    | [OpenPage, OpenPage, OpenPage, OpenPage]
    | [OpenPage, OpenPage, OpenPage, OpenPage, OpenPage];
  file?: OpenFile | null;
  /**
   * All that are open in this window, whatever file is in front. Named like that of the file.
   *
   * @maxItems 20
   */
  repositories?:
    | []
    | [string]
    | [string, string]
    | [string, string, string]
    | [string, string, string, string]
    | [string, string, string, string, string]
    | [string, string, string, string, string, string]
    | [string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string, string, string, string, string]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ];
}
