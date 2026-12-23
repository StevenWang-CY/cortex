/**
 * What somebody pressed, on its way to Cortex.
 *
 * Every press has a name, so that Cortex can tell a second press from the first one that
 * arrives twice. `instance` names the browser or the window, and no two have the same
 * names for their presses.
 */
import type { PickUpAct, SuggestionAct } from "../generated/cortex_schemas";
import { sha256Hex } from "./manifest";

/** Two presses on one thing within this time are one double click. */
const DOUBLE_MS = 1_000;

/**
 * A button on a suggestion. `rev` is the document that was on the screen: what it said is
 * what the person means. The same button on the same document is the same press, however
 * often it is made.
 */
export async function suggestionAct(act: Omit<SuggestionAct, "request_id">, rev: number, instance: string): Promise<SuggestionAct> {
    return { ...act, request_id: await nameOf(instance, act.id, rev, act.act) };
}

/**
 * Something to go on with, here and now or tomorrow. It can be wanted once more although
 * nothing on the screen has changed, so at another time it is another press.
 */
export async function pickUpAct(act: Omit<PickUpAct, "request_id">, at: number, instance: string): Promise<PickUpAct> {
    return { ...act, request_id: await nameOf(instance, ...act.ids, at) };
}

/** Tells whether `what` was pressed just before, by the same double click. */
export function doubleClicks(): (what: string, at: number) => boolean {
    let last = { what: "", at: Number.NEGATIVE_INFINITY };
    return (what, at) => {
        const again = what === last.what && at - last.at < DOUBLE_MS;
        last = { what, at };
        return again;
    };
}

async function nameOf(...parts: readonly (string | number)[]): Promise<string> {
    return (await sha256Hex(parts.join("\n"))).slice(0, 32);
}
