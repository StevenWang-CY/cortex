/**
 * A page that was opened for the person, in a tab of its own behind what they do.
 *
 * What they have used is theirs. So as long as nobody was in that tab, it can be closed
 * whatever it shows. Once somebody was, it is closed only if they ask for it themselves
 * and it still shows that page. The site may have given it another address since, and
 * whatever becomes of an address without the person's doing is written down.
 */
import type { ManifestAction } from "@shared/generated/cortex_schemas";
import { suggestionOf } from "@shared/wire/manifest";
import type { Inverse } from "@countermand/journal";
import type { Absent, Gone, Left, Made, Ready, Refused, Standing, Stuck, Undone, Unmade, Unsure } from "@countermand/participant";
import { digestOf, domainOf, onTheWeb, pageOf } from "../address";
import { closeOnce, type Undoing } from "./closing";
import { inFront, privately, type Tab, tabOf } from "./looking";

/** What it takes to close it again. */
export type Opened = {
    readonly kind: "tab";
    /** The page it opens on first, which only Cortex uses. */
    readonly marker: string;
    readonly url: string;
    /** Null until Chrome has said which tab it is. */
    readonly tab: number | null;
    /** When it was in front last, as Chrome dates a tab it has only just opened. As long as it says the same, nobody was there. Null once somebody was. */
    readonly seen: number | null;
    readonly rests: Rest | null;
    /** The run of the browser in which the tab has this number. */
    readonly run: string;
};

/** Where its site has taken the tab. An address may say more than anybody needs to know, so it is not kept. */
type Rest = {
    readonly page: string;
    readonly domain: string;
    /** Once somebody has gone on from there, whatever follows is theirs. */
    readonly state: "loading" | "loaded" | "left";
};

/** Something has become of a tab. */
export type Step =
    | { readonly tab: number; readonly what: "visited" }
    | {
        readonly tab: number;
        readonly address: string;
        readonly what:
            | "another page" // is there, and nobody says who wanted that
            | "sent on" // by the page that was there
            | "renamed" // the same page has another address
            | "loaded";
    };

const MARKER = "about:blank#cortex-created-tab=";
/** What Chrome says of a tab that is in no group. */
const NO_GROUP = -1;

// -- opening it --------------------------------------------------------------------

export async function toOpen(act: ManifestAction, run: string): Promise<Ready | Refused> {
    // What a search looks for is the whole target, as the card has shown it, and nothing else.
    const { target = "" } = suggestionOf(act);
    const url = act.capability === "search_error" ? `https://www.google.com/search?q=${encodeURIComponent(target)}` : target;
    if (!target || !onTheWeb(url)) return { kind: "refused", code: "no_address", detail: "There is no page to open" };
    const front = await inFront();
    if (!front) return { kind: "refused", code: "no_window", detail: "No browser window is open" };
    if (front.incognito) return privately();
    const wanted: Opened = { kind: "tab", marker: MARKER + crypto.randomUUID(), url, tab: null, seen: null, rests: null, run };
    return { kind: "ready", inverse: wanted };
}

/**
 * The tab opens on a page only Cortex uses. If the worker dies before the tab's
 * number is written down, that page still tells which tab it is.
 */
export async function open(
    wanted: Opened, amend: (inverse: Inverse) => Promise<void>, opening: (tab: number) => void,
): Promise<Made | Unmade | Unsure> {
    const { id, lastAccessed: seen = null } = await chrome.tabs.create({ url: wanted.marker, active: false });
    if (id === undefined) return { kind: "unsure", code: "no_identity", detail: "The browser opened a tab without saying which" };
    try {
        await amend({ ...wanted, tab: id, seen });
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
export async function lookFor(wanted: Opened, run: string): Promise<Standing | Absent | Unsure> {
    const marked = (await chrome.tabs.query({})).filter((tab) => isMarked(tab, wanted));
    const [tab] = marked;
    // Its number is written down before it goes on to the page. Without one it is nowhere else.
    if (!tab) return wanted.tab === null ? { kind: "absent" } : { kind: "standing", inverse: wanted };
    if (marked.length > 1 || tab.id === undefined) return { kind: "unsure", code: "cannot_tell", detail: "More than one tab could be the one" };
    return { kind: "standing", inverse: { ...wanted, tab: tab.id, run } };
}

/**
 * What is known of the tab after this step, if that is something new.
 *
 * As long as nobody was there, all that becomes of its address is its site's doing.
 * With somebody there it still is for the first page, for one that this page itself sends
 * them on to, and for what a page makes of its address until it has loaded.
 */
export async function follow(made: Opened, step: Step): Promise<Opened | null> {
    const { tab, seen, rests } = made;
    if (tab === null || tab !== step.tab) return null;
    if (step.what === "visited") return seen === null ? null : { ...made, seen: null };
    const { address, what } = step;
    if (!onTheWeb(address) || rests?.state === "left") return null;
    if (what === "loaded") return rests?.state === "loading" ? { ...made, rests: { ...rests, state: "loaded" } } : null;
    const page = await digestOf(address);
    if (page === rests?.page) return null;
    const isTheirs = rests && what !== "sent on" && !(what === "renamed" && rests.state === "loading") && !isUntouched(await tabOf(tab), made);
    if (isTheirs) return { ...made, rests: { ...rests, state: "left" } };
    return { ...made, rests: { page, domain: domainOf(address) ?? "", state: what === "renamed" && rests ? rests.state : "loading" } };
}

// -- closing it --------------------------------------------------------------------

export async function close(made: Opened, asked: boolean, run: string, undoing: Undoing): Promise<Undone | Gone | Left | Stuck> {
    const id = made.tab ?? -1, tab = await tabOf(id);
    const isOurs = tab !== null && await isOn(tab, made);
    // Nobody knows the run again either once the extension was loaded anew. But then the very tab is there.
    if (made.run !== run && !isOurs && tab?.lastAccessed !== made.seen) return afterRestart(made);
    if (!tab) return { kind: "gone", seen: { tab: id }, detail: "The tab was closed already" };
    if (tab.pinned) return { kind: "left", seen: { tab: id }, detail: "You have pinned this tab" };
    // The right page is not enough if nobody asked: the person may be reading it.
    const untouched = isUntouched(tab, made);
    if (!untouched && !isMarked(tab, made) && !(asked && isOurs)) return { kind: "left", seen: { tab: id }, detail: "You have used this tab since" };
    // Only a page somebody was on can ask them anything. If Chrome refuses, looking again says more than the error does.
    const told = untouched ? await chrome.tabs.remove(id).catch(() => undefined) : await closeOnce(id, undoing);
    if (told === "asks") return { kind: "stuck", code: "page_asks", detail: "The page asks before it lets itself be closed" };
    if (told === "told before") return { kind: "left", seen: { tab: id }, detail: "The page did not let itself be closed" };
    return await tabOf(id)
        ? { kind: "stuck", code: "not_closed", detail: "The browser did not close the tab" }
        : { kind: "undone", seen: { tab: id }, detail: "The tab is closed again" };
}

/** Every tab has another number now. What there is to go by are the domains it was on. */
async function afterRestart({ url, rests }: Opened): Promise<Gone | Left> {
    const seen = { restarted: true }, was = new Set([domainOf(url), rests?.domain]);
    const domains = (await chrome.tabs.query({})).map((tab) => domainOf(tab.url || tab.pendingUrl));
    if (domains.some((domain) => domain !== null && was.has(domain))) {
        return { kind: "left", seen, detail: "The browser was started anew since, and this tab could be your own" };
    }
    return rests
        ? { kind: "gone", seen, detail: "The page is no longer open" }
        : { kind: "left", seen, detail: "The browser was started anew since, and nobody can tell whether the page is still open" };
}

// -- looking at it -----------------------------------------------------------------

/** Nobody was in it, and nobody has done anything with it from outside. */
function isUntouched(tab: Tab | null, { seen }: Opened): boolean {
    return tab !== null && !tab.active && tab.lastAccessed === seen && !tab.pinned && !tab.mutedInfo?.muted && tab.groupId === NO_GROUP;
}

/** Whether it is on the page it was opened for, whatever address that has by now. */
async function isOn(tab: Tab, made: Opened): Promise<boolean> {
    if (isMarked(tab, made) || [tab.url, tab.pendingUrl].some((address) => pageOf(address) === pageOf(made.url))) return true;
    return !!made.rests && await digestOf(tab.url) === made.rests.page;
}

/** It has not gone on yet from the page only Cortex uses. */
function isMarked({ url, pendingUrl }: Tab, { marker }: Opened): boolean {
    return url === marker || pendingUrl === marker;
}
