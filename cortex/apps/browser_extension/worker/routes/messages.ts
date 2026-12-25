/**
 * What our own pages and the scripts on the learning sites tell the worker, and
 * who takes it.
 *
 * A press counts only from one of our pages. A script on a site shares a process
 * with that site, so whatever it sends may have been written by the site.
 */
import type { Press, Report } from "../../between/messages";

type Sender = chrome.runtime.MessageSender;
type Table<Message extends { readonly type: string }> = {
    readonly [Kind in Message["type"]]: (message: Extract<Message, { readonly type: Kind }>, sender: Sender) => unknown;
};

export interface Tables {
    readonly presses: Table<Press>;
    readonly reports: Table<Report>;
}

/** The answer comes once it is through, and is `false` if nothing came of it. It never says anything else about the world. */
export async function route(tables: Tables, message: unknown, sender: Sender): Promise<boolean> {
    if (sender.id !== chrome.runtime.id) return false;
    const { type } = (message ?? {}) as { readonly type?: unknown };
    const table = sender.url?.startsWith(chrome.runtime.getURL("")) ? tables.presses : tables.reports;
    if (typeof type !== "string" || !Object.hasOwn(table, type)) return false;
    const take = (table as Readonly<Record<string, (message: unknown, sender: Sender) => unknown>>)[type];
    return await take?.(message, sender) !== false;
}
