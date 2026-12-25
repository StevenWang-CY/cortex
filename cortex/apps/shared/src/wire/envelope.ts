/**
 * What is around every message between Cortex and its clients.
 *
 * The twin of `WSMessage` in `cortex/libs/schemas/ws_message.py`. Whatever is said is
 * dated by two clocks and names the process that says it, because after a restart
 * everything counts anew.
 */
import type { MessageType, WSMessage } from "../generated/cortex_schemas";

/** The version of the protocol that is spoken here. */
export const PROTOCOL = "3.0";

export type Payload = Readonly<Record<string, unknown>>;

/** What can be said. */
export type Said = MessageType;

/** What Cortex has said, as far as anybody here looks at it. */
export interface Frame {
    readonly type: string;
    readonly payload: Payload;
    /** Names a question. Its answer has the same name. */
    readonly correlation: string | null;
    /** Names the process that said it. */
    readonly boot: string;
}

interface Sender {
    /** Names this process, and the clock behind its monotonic times. */
    readonly boot: string;
    /** Counts what this process has said. */
    readonly sequence: number;
    /** The question, if this is an answer. */
    readonly answers?: string | null;
}

/** Put a message into its envelope. */
export function sealed(type: Said, payload: object, { boot, sequence, answers = null }: Sender): string {
    const message: WSMessage = {
        type,
        payload: { ...payload },
        sequence,
        protocol_version: PROTOCOL,
        event_id: crypto.randomUUID(),
        boot_id: boot,
        sent_at_unix_ms: Date.now(),
        sent_at_mono_ns: Math.round(performance.now() * 1_000_000),
        correlation_id: answers,
    };
    return JSON.stringify(message);
}

/** Take a message out of its envelope. Null if nobody can read it. */
export function opened(text: string): Frame | null {
    let raw: unknown;
    try {
        raw = JSON.parse(text);
    } catch {
        return null;
    }
    if (!isObject(raw) || typeof raw.type !== "string" || !isObject(raw.payload)) return null;
    const { type, payload, correlation_id: question, boot_id: boot } = raw;
    return {
        type,
        payload,
        correlation: typeof question === "string" && question !== "" ? question : null,
        boot: typeof boot === "string" ? boot : "",
    };
}

export function isObject(value: unknown): value is Payload {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** What somebody has written who may write anything: its fields, or none. */
export function fieldsOf(value: unknown): Payload {
    return isObject(value) ? value : {};
}
