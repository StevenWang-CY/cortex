/**
 * Everything Cortex can change in this browser, and how it takes it back: open a
 * page, open a search, bring a tab forward.
 *
 * What a person has used since is theirs. A tab counts as used once it was in
 * front, or shows another page than the one it was opened with.
 */
import type { ManifestAction } from "@shared/generated/cortex_schemas";
import { sha256Hex, suggestionOf } from "@shared/wire/manifest";
import type { Inverse } from "@countermand/journal";
import {
    type Absent, type Already, type Effects, type Gone, type Left, type Made, type Ready, type Refused,
    sameMoment, type Standing, type Stuck, type Undone, type Unmade, type Unsure,
} from "@countermand/participant";
import { inTime } from "@shared/wire/in-time";
import { mayBeSameSite, onTheWeb, parse } from "../address";
import { closeOnce } from "./closing";

type Tab = chrome.tabs.Tab;

/** A tab that was opened for the person. */
interface Opened {
    readonly kind: "tab";
    /** The page it opens on first, which only Cortex uses. */
    readonly marker: string;
    readonly url: string;
    /** Null until Chrome has said which tab it is. */
    readonly tab: number | null;
    readonly since: number;
    readonly run: string;
}

/** A tab that was brought forward. */
interface Raised {
    readonly kind: "raised";
    readonly tab: number;
    /** What was in front in its window, and the page it showed. */
    readonly over: number;
    readonly page: string;
    /** The window the person was in, if that was another one. */
    readonly from: number | null;
    readonly since: number;
    readonly run: string;
}

export const MARKER = "about:blank#cortex-created-tab=";
/** Chrome dates a tab that was never in front by its creation. */
export const CREATED_WITHIN_MS = 5_000;
/** Every other command waits for the one at hand, and the browser may never come back from a call. */
const PATIENCE_MS = 10_000;

/** `run` names this run of the browser. `opening` hears which tab is about to be sent to its page. */
export function tabEffects(run: () => Promise<string>, opening: (tab: number) => void): Effects<ManifestAction> {
    /** The pages Chrome is still opening. They may appear after nobody waits for them any more. */
    const underWay = new Set<string>();
    return {
        async prepare(act) {
            const now = await run();
            return inTime(act.capability === "highlight_tab" ? lookAt(act, now) : toOpen(act, now), PATIENCE_MS);
        },
        async make(_act, inverse, amend) {
            const wanted = read(inverse);
            if (wanted.kind === "raised") return inTime(raise(wanted), PATIENCE_MS);
            let late = false;
            // Whoever is late finds that it can no longer be written down, and closes the tab again.
            const note = async (better: Inverse): Promise<void> => {
                if (late) throw new Error("nobody waits for this tab any more");
                await amend(better);
            };
            underWay.add(wanted.marker);
            try {
                return await inTime(openTab(wanted, note, opening).finally(() => { underWay.delete(wanted.marker); }), PATIENCE_MS);
            } finally {
                late = true;
            }
        },
        async find(inverse) {
            const wanted = read(inverse);
            if (wanted.kind === "raised") return { kind: "standing", inverse };
            if (underWay.has(wanted.marker)) throw new Error("the browser is still opening it");
            return inTime(lookFor(wanted, await run()), PATIENCE_MS);
        },
        async undo(inverse, asked) {
            const made = read(inverse);
            const restarted = made.run !== await run();
            return inTime<Undone | Gone | Left | Stuck>(made.kind === "tab" ? closeTab(made, asked, restarted) : putBack(made, asked, restarted), PATIENCE_MS);
        },
    };
}

// -- opening a page ----------------------------------------------------------------

async function toOpen(act: ManifestAction, run: string): Promise<Ready | Refused> {
    // What a search looks for is the whole target, as the card has shown it, and nothing else.
    const { target = "" } = suggestionOf(act);
    const url = act.capability === "search_error" ? `https://www.google.com/search?q=${encodeURIComponent(target)}` : target;
    if (!target || !onTheWeb(url)) return { kind: "refused", code: "no_address", detail: "There is no page to open" };
    const front = await inFront();
    if (!front) return { kind: "refused", code: "no_window", detail: "No browser window is open" };
    if (front.incognito) return privately();
    return { kind: "ready", inverse: { kind: "tab", marker: MARKER + crypto.randomUUID(), url, tab: null, since: Date.now(), run } };
}

/**
 * The tab opens on a page only Cortex uses. If the worker dies before the tab's
 * number is written down, that page still tells which tab it is.
 */
async function openTab(
    wanted: Opened, amend: (inverse: Inverse) => Promise<void>, opening: (tab: number) => void,
): Promise<Made | Unmade | Unsure> {
    const { id } = await chrome.tabs.create({ url: wanted.marker, active: false });
    if (id === undefined) return { kind: "unsure", code: "no_identity", detail: "The browser opened a tab without saying which" };
    try {
        await amend({ ...wanted, tab: id });
        opening(id);
        await chrome.tabs.update(id, { url: wanted.url });
    } catch {
        // If it cannot be closed either, that error says that nobody can be sure.
        await chrome.tabs.remove(id);
        return { kind: "unmade", code: "not_opened", detail: "The browser did not open the page" };
    }
    // Where the site sends the tab from there is the site's affair.
    return { kind: "made", seen: { tab: id }, detail: "The page is open in a new tab" };
}

/** The worker died while opening it. */
async function lookFor(wanted: Opened, run: string): Promise<Standing | Absent | Unsure> {
    const marked = (await chrome.tabs.query({})).filter((tab) => shows(tab, wanted.marker));
    const [tab] = marked;
    // Its number is written down before it goes on to the page. Without one it is nowhere else.
    if (!tab) return wanted.tab === null ? { kind: "absent" } : { kind: "standing", inverse: { ...wanted } };
    if (marked.length > 1 || tab.id === undefined) return { kind: "unsure", code: "cannot_tell", detail: "More than one tab could be the one" };
    return { kind: "standing", inverse: { ...wanted, tab: tab.id, run } };
}

async function closeTab(made: Opened, asked: boolean, restarted: boolean): Promise<Undone | Gone | Left | Stuck> {
    if (restarted) {
        // Every tab has another number now, and the site may have sent this one on to another page.
        const alike = (await chrome.tabs.query({})).some(({ url, pendingUrl }) => mayBeSameSite(url || pendingUrl, made.url));
        return alike
            ? { kind: "left", seen: { restarted }, detail: "The browser was started anew since, and this tab could be your own" }
            : { kind: "gone", seen: { restarted }, detail: "The tab was closed already" };
    }
    const id = made.tab ?? -1;
    const tab = await tabOf(id);
    if (!tab) return { kind: "gone", seen: { tab: id }, detail: "The tab was closed already" };
    const untouched = !tab.active && tab.lastAccessed !== undefined && tab.lastAccessed <= made.since + CREATED_WITHIN_MS;
    // The right page is not enough if nobody asked: the person may be reading it.
    const ours = untouched || shows(tab, made.marker) || (asked && shows(tab, made.url));
    if (!ours) return { kind: "left", seen: { tab: id }, detail: "You have used this tab since" };
    // Only a page somebody was on can ask them anything. If Chrome refuses, looking again says more than the error does.
    const told = untouched ? await chrome.tabs.remove(id).catch(() => undefined) : await closeOnce(id);
    if (told === "asks") return { kind: "stuck", code: "page_asks", detail: "The page asks before it lets itself be closed" };
    if (told === "told before") return { kind: "left", seen: { tab: id }, detail: "The page did not let itself be closed" };
    return await tabOf(id)
        ? { kind: "stuck", code: "not_closed", detail: "The browser did not close the tab" }
        : { kind: "undone", seen: { tab: id }, detail: "The tab is closed again" };
}

// -- bringing a tab forward -----------------------------------------------------------

/** A tab is named by its number and its page together: numbers move on, and pages are open twice. */
async function lookAt(act: ManifestAction, run: string): Promise<Ready | Already | Refused> {
    const { tab_id: id, page } = suggestionOf(act).metadata ?? {};
    const tab = typeof id === "number" ? await tabOf(id) : null;
    if (!tab?.id || (typeof page === "string" && page !== await digestOf(tab.url))) {
        return { kind: "refused", code: "tab_unavailable", detail: "That tab is no longer there" };
    }
    const front = await inFront();
    if (tab.incognito || front?.incognito) return privately();
    if (front?.id === tab.id) return { kind: "already", seen: { tab: tab.id }, detail: "That tab was in front already" };
    const [over] = await chrome.tabs.query({ active: true, windowId: tab.windowId });
    if (over?.id === undefined) return { kind: "refused", code: "tab_unavailable", detail: "That tab is no longer there" };
    return {
        kind: "ready",
        inverse: {
            kind: "raised", tab: tab.id, over: over.id, page: await digestOf(over.url),
            from: front && front.windowId !== tab.windowId ? front.windowId : null, since: Date.now(), run,
        },
    };
}

async function raise(wanted: Raised): Promise<Made | Unsure> {
    const { windowId } = await chrome.tabs.update(wanted.tab, { active: true }) ?? {};
    if (wanted.from !== null && windowId !== undefined) await chrome.windows.update(windowId, { focused: true });
    return (await tabOf(wanted.tab))?.active
        ? { kind: "made", seen: { tab: wanted.tab }, detail: "The tab is in front" }
        : { kind: "unsure", code: "not_in_front", detail: "The tab did not come to the front" };
}

async function putBack(made: Raised, asked: boolean, restarted: boolean): Promise<Undone | Gone | Left | Stuck> {
    const stays = (detail: string): Left => ({ kind: "left", seen: { tab: made.tab }, detail });
    if (restarted) return stays("The browser was started anew since");
    const over = await tabOf(made.over);
    if (over?.active) return { kind: "gone", seen: { tab: made.over }, detail: "You had gone back already" };
    if (!(await tabOf(made.tab))?.active) return stays("You have moved on to another tab since");
    if (!asked && !sameMoment(made.since, Date.now())) return stays("You have been there since, so it stays in front");
    if (!over || await digestOf(over.url) !== made.page) return stays("The tab you came from is no longer there");
    await chrome.tabs.update(made.over, { active: true });
    // The window may be gone. The tab is back either way.
    if (made.from !== null) await chrome.windows.update(made.from, { focused: true }).catch(() => undefined);
    return (await tabOf(made.over))?.active
        ? { kind: "undone", seen: { tab: made.over }, detail: "You are back where you were" }
        : { kind: "stuck", code: "not_in_front", detail: "The earlier tab did not come back" };
}

// -- looking -------------------------------------------------------------------------

function privately(): Refused {
    return { kind: "refused", code: "private_window", detail: "Cortex leaves private windows alone" };
}

/** The journal keeps what these functions wrote themselves. */
function read(inverse: Inverse): Opened | Raised {
    if (inverse.kind !== "tab" && inverse.kind !== "raised") throw new Error("this is not about a tab");
    return inverse as unknown as Opened | Raised;
}

async function inFront(): Promise<Tab | undefined> {
    const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
    return tab;
}

/** Null if the browser says that there is no such tab. Any other trouble says nothing about the tab, and is not kept back. */
async function tabOf(id: number): Promise<Tab | null> {
    return chrome.tabs.get(id).catch((error: unknown) => {
        if (/no tab with id/i.test(String(error))) return null;
        throw error;
    });
}

function shows(tab: Tab, url: string): boolean {
    const wanted = normal(url);
    return [tab.url, tab.pendingUrl].some((at) => at !== undefined && normal(at) === wanted);
}

/** Enough to know a page again, without keeping its address. */
export async function digestOf(url: string | undefined): Promise<string> {
    return url ? (await sha256Hex(url)).slice(0, 16) : "";
}

function normal(url: string): string {
    return parse(url)?.href ?? url;
}
