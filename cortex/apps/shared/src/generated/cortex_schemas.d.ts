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
  "Accepted" | "Wrong Answer" | "Runtime Error" | "Time Limit Exceeded" | "Memory Limit Exceeded" | "Compile Error";
/**
 * What it is about; see ``MessageType``.
 */
export type MessageType =
  | "AUTH"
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
  | "MACS_VIEW"
  | "SUGGESTION_ACT"
  | "PICK_UP_ACT"
  | "PAUSE_ACT"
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
  | "BREATHING_SCREEN"
  | "ACTIVITY_SYNC"
  | "LEETCODE_CONTEXT_UPDATE"
  | "IN_FRONT"
  | "STEP"
  | "RAISE_DASHBOARD"
  | "CONNECTED"
  | "CAMERA_ACT"
  | "LOOK_VIEW"
  | "BREATH"
  | "STATE_WATCH"
  | "STATE_UPDATE"
  | "COST_REQUEST"
  | "COST_RESPONSE"
  | "TEST_PROVIDER"
  | "TEST_PROVIDER_RESULT";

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
 * Summary of a single learning activity from the browser.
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
  /**
   * Auto-extracted topic tags
   */
  topic_tags?: string[];
  /**
   * ~200 chars of visible text when leaving
   */
  context_snapshot?: string;
}
/**
 * Daily activity timeline — aggregated from browser extension syncs.
 */
export interface ActivityTimeline {
  /**
   * Date string YYYY-MM-DD
   */
  date: string;
  /**
   * Activities for this date
   */
  activities?: ActivitySummary[];
  /**
   * Total learning seconds for the day
   */
  total_learning_s?: number;
  /**
   * Most frequent topic tags
   */
  dominant_topics?: string[];
}
/**
 * A Mac that knows the code and waits for a yes.
 */
export interface ArrivalView {
  label: string;
  model: string;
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
  /**
   * How many tabs there are of each kind
   */
  tab_type_classification?: {
    [k: string]: number;
  };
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
   * First 16 hex digits of the SHA-256 of the page's address. The browser's number for a tab may belong to another page later; this tells.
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
   * Extracted topic/query from tab title
   */
  topic_hint?: string;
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
 * P0 §3.9: one ranked driver behind the current state transition.
 *
 * The daemon emits a list of these (top 2-3) alongside each
 * :class:`InterventionPlan` so the UI can render a structured "Why?"
 * drilldown — name, current value, baseline, percent change, and a
 * 60-sample 1-Hz sparkline buffer. Unlike the legacy free-text
 * ``causal_explanation`` string this payload is engine-computed, not
 * LLM-composed, and is therefore safe to compare against observable
 * values in the F09 verifier.
 *
 * Privacy: ``samples_60s`` is the most recent 60 seconds of 1-Hz
 * aggregates only; raw frame data never enters this buffer.
 */
export interface CausalSignal {
  /**
   * Signal label (e.g. 'HRV', 'Tab switches')
   */
  name: string;
  /**
   * Latest 1-Hz aggregate observed by the daemon
   */
  current_value: number;
  /**
   * User's personal baseline for this signal (None if unknown)
   */
  baseline_value?: number | null;
  /**
   * Display unit (ms, bpm, /min, °, …)
   */
  unit: string;
  /**
   * Percent change vs baseline; sign carries direction
   */
  delta_pct?: number | null;
  /**
   * Last 60 1-Hz samples for sparkline rendering
   *
   * @maxItems 60
   */
  samples_60s?: number[];
  /**
   * Rank of this signal within the explanation (primary first)
   */
  severity?: "primary" | "secondary" | "tertiary";
}
/**
 * Something the person can press, and what it asks for.
 */
export interface Choice {
  act: "do" | "undo" | "not_now" | "why" | "close";
  label: string;
  /**
   * Drawn with the highlighter: it can still be undone.
   */
  marked?: boolean;
}
export interface DaemonStatusResponse {
  command: "status";
  status: "running" | "stopped";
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
   * ISO date. A document from yesterday is not today's.
   */
  day: string;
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
   * Where the marker stands. Past days have none.
   */
  now?: number | null;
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
 * A labelled hour.
 */
export interface Tick {
  at: number;
  label: string;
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
   * For example 'away since 14:02'.
   */
  note?: string | null;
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
   * A fact: 'the same error for 29 minutes'.
   */
  text: string;
}
/**
 * Cortex spoke at this moment.
 */
export interface Mark {
  lane: number;
  at: number;
}
/**
 * A stretch of the day at this Mac, for a press on the line.
 */
export interface Part {
  start: number;
  end: number;
  /**
   * '9:14 to 10:08, in one piece.'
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
  word: "hard" | "easy" | "not one thing";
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
}
/**
 * Reply to a request for past days, the latest first.
 */
export interface DaysView {
  days?: PastDay[];
  /**
   * Above the days, with the first of them.
   */
  finding?: Finding | null;
  /**
   * Hours of the day, from 0 to 24, in which Cortex says nothing because of a finding, also once there is nothing more to tell about it. Set in ink above the days.
   */
  quiet?: [number, number] | null;
  /**
   * Ask again with this date for more.
   */
  before?: string | null;
}
/**
 * One thing the last weeks have in common, and what can be done with it.
 */
export interface Finding {
  id: string;
  /**
   * 'Nine to eleven is your deepest time.'
   */
  title: string;
  /**
   * 'On eleven of the last thirteen days.'
   */
  text?: string;
  /**
   * 'keep' does what the label says from now on, 'let_go' ends it.
   */
  act?: ("keep" | "let_go") | null;
  /**
   * 'Keep it quiet'.
   */
  label?: string;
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
 * LLM analysis of the current error.
 */
export interface ErrorAnalysis {
  /**
   * Classified error type (syntax, import, type, runtime, etc.)
   */
  error_type: string;
  /**
   * Identified root cause
   */
  root_cause: string;
  /**
   * Suggested code fix or approach
   */
  suggested_fix?: string;
  /**
   * Pre-crafted search query for this error
   */
  search_query?: string;
  /**
   * URL to relevant documentation, if identifiable
   */
  relevant_doc_url?: string;
  /**
   * The specific abstraction or function that is failing
   */
  failing_abstraction?: string;
  /**
   * File:line location of the failing symbol
   */
  symbol_location?: string;
  /**
   * Classified root cause category
   */
  root_cause_category?:
    | "type_mismatch"
    | "null_reference"
    | "missing_import"
    | "logic_error"
    | "api_misuse"
    | "concurrency"
    | "config"
    | "other";
  /**
   * Smallest code change that fixes the issue
   */
  minimal_edit?: string;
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
 * A person pressed the button of a finding, or put it away.
 */
export interface FindingAct {
  id: string;
  act: "keep" | "let_go" | "close";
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
  finding?: Finding | null;
  /**
   * Which browser or editor does not say what is in it.
   */
  silent?: string;
  /**
   * The button for that: 'Connect Chrome'.
   */
  connect?: string;
  hard?: HardRow | null;
  look?: LookRow | null;
}
/**
 * The row in which somebody can say that it is hard going.
 */
export interface HardRow {
  /**
   * What it does, or 'Said at 14:32, until about 16:30.'
   */
  text: string;
  /**
   * Then the button takes it back.
   */
  said?: boolean;
  label: string;
}
/**
 * The row about looking whether somebody is there.
 */
export interface LookRow {
  /**
   * 'macOS will ask you first.', or when it last looked.
   */
  note?: string;
  /**
   * Set if macOS forbids it: the button that opens its settings.
   */
  allow?: string;
  /**
   * Only if there is a choice. The one of this Mac comes first.
   */
  cameras?: CameraChoice[];
}
/**
 * The answer to ``FORGET_EVERYTHING``.
 */
export interface Forgotten {
  /**
   * Nothing of it is kept here any more
   */
  forgotten: boolean;
}
/**
 * The key of this Mac, which an extension cannot read by itself.
 */
export interface GetAuthTokenMessage {
  command: "get_auth_token";
}
export interface GetAuthTokenResponse {
  command: "get_auth_token";
  status: "ok";
  auth_token: string;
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
 * Complete intervention plan from LLM engine.
 *
 * This is the structured output the LLM produces, which is then
 * validated and executed by the intervention engine.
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
  /**
   * Elements to hide/fold
   */
  hide_targets?: string[];
  ui_plan: UIPlan;
  /**
   * Tone of intervention text
   */
  tone?: "direct" | "supportive" | "minimal";
  /**
   * Executable actions the user can approve
   */
  suggested_actions?: SuggestedAction[];
  /**
   * Detailed error analysis with suggested fixes
   */
  error_analysis?: ErrorAnalysis | null;
  /**
   * Per-tab keep/close/group recommendations
   */
  tab_recommendations?: TabRecommendations | null;
  /**
   * Why Cortex triggered this intervention, referencing specific signals
   */
  causal_explanation?: string;
  /**
   * URL of the active tab at trigger time, stamped by the daemon so surfaces can scope the intervention to its originating page. None when no active-tab URL was available.
   */
  trigger_url?: string | null;
  /**
   * 2-3 dominant signals behind the trigger; first is primary
   *
   * @maxItems 3
   */
  causal_signals?: [] | [CausalSignal] | [CausalSignal, CausalSignal] | [CausalSignal, CausalSignal, CausalSignal];
  /**
   * Consent ladder level for this intervention
   */
  consent_level?: "observe" | "suggest" | "preview" | "reversible_act" | "autonomous_act";
  /**
   * Non-fatal validation or grounding warnings to surface in debug UI
   */
  plan_warnings?: string[];
  /**
   * Daemon-stamped plan metadata (e.g. {'source': 'fallback'}) and prompt-budget telemetry (e.g. {'context_truncated_sections': ['terminal_errors']}). Never trust this field for executor decisions — it is purely an observability hint.
   */
  metadata?: {
    [k: string]: unknown;
  };
}
/**
 * P0 §3.6: a single micro-step with toggleable completion status.
 *
 * Tracks the lifecycle of an intervention's individual next-actions so
 * the daemon can persist progress across reconnects and the surfaces
 * can render check/strike-through state idempotently.
 */
export interface MicroStep {
  /**
   * Human-readable step text shown to the user
   */
  text: string;
  /**
   * Current completion status
   */
  status?: "pending" | "done" | "skipped";
  /**
   * When the user first acted on this step (toggled non-pending)
   */
  started_at?: string | null;
  /**
   * When the user marked this step done or skipped
   */
  completed_at?: string | null;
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
   * Place of the tab in the list the model was shown; it names no tab later on
   */
  tab_index?: number | null;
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
 * Complete tab triage from LLM.
 */
export interface TabRecommendations {
  tabs?: TabRecommendation[];
  /**
   * Summary of tab triage reasoning
   */
  summary?: string;
}
/**
 * LLM recommendation for a single tab.
 */
export interface TabRecommendation {
  /**
   * Integer index into the context tab list
   */
  tab_index: number;
  /**
   * Tab title for display
   */
  tab_title?: string;
  /**
   * Recommended action for this tab
   */
  action: "keep" | "close" | "group" | "bookmark_and_close";
  /**
   * Why this recommendation
   */
  reason?: string;
  /**
   * Relevance to current task
   */
  relevance_score?: number;
  /**
   * Group name if action is 'group'
   */
  group_name?: string | null;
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
export interface MacView {
  id: string;
  label: string;
  /**
   * 'Speaks for Cortex until you move'.
   */
  line: string;
  here?: boolean;
  speaks?: boolean;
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
   * 'Connected through relay.example.com'.
   */
  line: string;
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
  unsent?: number;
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
 * A person said how a stretch of their day was, or took that back.
 */
export interface SaidAct {
  word: "hard" | "easy" | "not one thing";
  /**
   * Together with `end`. Without both it is about now: 'It is hard going'.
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
   * 'Silent until Monday. You let it pass three times in a row.'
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
 * Whether it runs.
 */
export interface StatusMessage {
  command: "status";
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
   * 'Chrome', 'VS Code'.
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
  act: "do" | "undo" | "not_now" | "why" | "close";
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
   * Beside the button: 'for four more minutes'.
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
   * Envelope schema version. Legacy decoded frames are 1.0.
   */
  schema_version?: string;
  /**
   * Negotiated transport protocol version.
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
   * @deprecated
   * Deprecated v1 compatibility mirror of sent_at_unix_ms in UTC Unix seconds. Never use for elapsed-time decisions.
   */
  timestamp?: number | null;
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
