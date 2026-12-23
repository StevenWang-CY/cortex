/**
 * The small program the app installs beside the browser. It can do what an
 * extension cannot: start and stop Cortex, bring its window forward, and read
 * the key that opens the connection to it.
 *
 * Every question starts a process, so nobody asks without a reason, and the key
 * is kept once it is known.
 */
import type { LaunchResponse, RaiseDashboardResponse, StopResponse } from "@shared/generated/cortex_schemas";
import { inTime, Late } from "@shared/wire/in-time";
import { NATIVE_HOST } from "./where";

/** The good answers. The words are those of `cortex/libs/schemas/native_messaging.py`. */
interface Answers {
    get_auth_token: string;
    /** "timeout": the app was opened and is taking its time. */
    launch: Exclude<LaunchResponse["status"], "error">;
    stop: Exclude<StopResponse["status"], "error">;
    raise_dashboard: RaiseDashboardResponse["status"];
}
export type Command = keyof Answers;
type Answer = { readonly [name: string]: unknown };

/** No usable answer came. */
export class Unanswered extends Error {
    override name = "Unanswered";

    constructor(readonly why: "missing" | "late" | "failed", message: string) {
        super(message);
    }
}

export type Ask = <C extends Command>(command: C, within?: number) => Promise<Answers[C]>;

/** What the browser says if the program is not there, or not for this extension. */
const MISSING = /not found|forbidden/i;
const KEY = /^[0-9a-f]{32,1024}$/;

/** An answer counts only if it is one of those the program gives to this very question. */
const READ: { readonly [C in Command]: (answer: Answer) => Answers[C] | null } = {
    get_auth_token: ({ status, auth_token: key }) => (status === "ok" && typeof key === "string" && KEY.test(key) ? key : null),
    launch: ({ status }) => (status === "launched" || status === "already_running" || status === "timeout" ? status : null),
    stop: ({ status }) => (status === "stopped" ? status : null),
    raise_dashboard: ({ status }) => (status === "ok" ? status : null),
};

export const ask: Ask = async (command, within = 8_000) => {
    const message = command === "raise_dashboard" ? { command, target: "dashboard" } : { command };
    try {
        const said: unknown = await inTime(chrome.runtime.sendNativeMessage(NATIVE_HOST, message), within);
        const answer = (typeof said === "object" && said !== null ? said : {}) as Answer;
        const read = answer.command === command ? READ[command](answer) : null;
        if (read !== null) return read;
        throw new Unanswered("failed", typeof answer.error === "string" ? answer.error : `an unreadable answer to ${command}`);
    } catch (error) {
        if (error instanceof Unanswered) throw error;
        const text = error instanceof Error ? error.message : String(error);
        throw new Unanswered(error instanceof Late ? "late" : MISSING.test(text) ? "missing" : "failed", text);
    }
};
