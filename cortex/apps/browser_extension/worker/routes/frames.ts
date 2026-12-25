/** What Cortex says, and who here takes it. */
import type { MessageType } from "@shared/generated/cortex_schemas";
import type { Frame } from "@shared/wire/envelope";

export type Heard =
    | "SETTINGS_SYNC"
    | "DAY_VIEW"
    | "SUGGESTION_VIEW"
    | "INTERVENTION_APPLY"
    | "INTERVENTION_RESTORE"
    | "INTERVENTION_TRANSACTION_STATE"
    | "INTERVENTION_RECEIPT_REJECTED"
    | "CONTEXT_REQUEST"
    | "WORKSPACE_REPORT"
    | "FORGET_EVERYTHING"
    | "FORGET_DAYS";

export type Frames = Readonly<Record<Heard, (frame: Frame) => unknown>>;

export function hear(frames: Frames, frame: Frame): void {
    if (Object.hasOwn(frames, frame.type)) frames[frame.type as Heard](frame);
}

/** Not for a browser: what clients say themselves, how they are let in, and what the desktop and the editor are told. */
type Others =
    | "AUTH" | "AUTH_PROOF" | "AUTH_OK" | "PROTOCOL_ERROR" | "IDENTIFY" | "ERROR" | "SHUTDOWN"
    | "SUGGESTION_ACT" | "PICK_UP_ACT" | "PAUSE_ACT" | "GOAL_SET" | "INTERVENTION_RECEIPT"
    | "CONTEXT_RESPONSE" | "ACTIVITY_SYNC" | "LEETCODE_CONTEXT_UPDATE"
    | "REQUEST_DAYS" | "DAYS_VIEW" | "REQUEST_SESSIONS" | "SESSIONS" | "MACS_VIEW"
    | "BREATHING_SCREEN" | "RAISE_DASHBOARD" | "STATE_WATCH" | "STATE_UPDATE" | "CONNECTED" | "MAC_NEWS"
    | "PAGE_WATCH" | "FOCUS_VIEW" | "CAMERA_VIEW" | "FACE" | "QUESTION_VIEW" | "SPOKEN_VIEW" | "SAID_ACT" | "SPEAK_ACT" | "FORGET_FOCUS"
    | "CAMERA_ACT" | "LOOK_VIEW" | "BREATH" | "IN_FRONT" | "STEP"
    | "REQUEST_VIEW" | "REQUEST_ACT" | "REQUEST_WENT" | "WENT_VIEW" | "REQUEST_CLAUDE" | "CLAUDE_VIEW";

type Nothing<Forgotten extends never> = Forgotten;
/** Does not compile once Cortex has a message that is in neither list. */
export type Complete = Nothing<Exclude<MessageType, Heard | Others>>;
