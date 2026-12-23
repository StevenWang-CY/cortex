/**
 * "Stay on this": distracting sites wait, for some minutes or until the person
 * lets go. It belongs to this browser, and holds whether or not Cortex runs.
 * While Cortex is paused, it rests.
 *
 * Our page stands in for such a site only when a tab arrives there from somewhere
 * else. A page somebody is on is never replaced. That goes for every page of that
 * site in the same tab, and in a tab a link on it opens. It goes for a page they
 * return to as well, with Back, by opening a closed tab again or with the browser
 * itself: to stand in for it would cost them the pages ahead of it. And what
 * Cortex opens for them, or offers to carry on with, is no distraction.
 *
 * Chrome says where a tab is going only once it is there. So the site always lies
 * right behind our page in the tab's history: one step back is the site, and two
 * are the page the person came from. Our page never goes on by itself.
 */
import { onTheWeb } from "../address";
import { once } from "../once";
import { Turns } from "../turns";
import { NAMES, siteOf } from "./sites";

/** What is remembered while somebody stays. */
export interface Staying {
    /** Null: until they let go. */
    readonly ends: number | null;
    /** Sites they went to anyway, this time. */
    readonly opened: readonly string[];
    /** Which tabs are on such a site, by their numbers. */
    readonly there: Tabs;
    /** Which tabs show our page, and the site it stands in for. */
    readonly held: Tabs;
}

type Tabs = Readonly<Record<string, string>>;

/** What the pages are told about it. */
export interface Stance {
    readonly staying: Staying | null;
    /** Sites that never wait, because the person said so. */
    readonly always: readonly string[];
}

/** A tab has got somewhere. */
export interface Arrival {
    readonly tab: number;
    readonly address: string;
    /** It was there before: with the browser's Back or Forward, reloaded, or brought back. */
    readonly returning: boolean;
}

export interface Opening {
    readonly from: number;
    readonly tab: number;
    readonly address: string;
}

interface Ports {
    readonly changed: (stance: Stance) => void;
    /** Cortex is paused, or offers this very page itself. */
    readonly free: (address: string) => Promise<boolean>;
    readonly now: () => number;
}

const STAYING = "staying";
const ALWAYS = "let_through";
export const OVER = "stay-over";
const PAGE = "away.html";

export class Focus {
    private stance: Stance = { staying: null, always: [] };
    /** Tabs that are on their way to a page the person has agreed to, or on from a page they are on. */
    private readonly expected = new Set<number>();
    private readonly turns = new Turns("staying on it went wrong");
    private readonly open = once(async () => {
        const { [STAYING]: staying, [ALWAYS]: always } = await chrome.storage.local.get([STAYING, ALWAYS]);
        this.stance = { staying: (staying as Staying | undefined) ?? null, always: (always as readonly string[] | undefined) ?? [] };
    });

    constructor(private readonly ports: Ports) {}

    /** What is remembered from before. Throws if it cannot be read: that is not the same as nothing. */
    async now(): Promise<Stance> {
        await this.open();
        return this.stance;
    }

    /** Zero minutes: until they let go. */
    stay(minutes: number): Promise<void> {
        return this.next(async () => {
            const ends = minutes > 0 ? this.ports.now() + minutes * 60_000 : null;
            await this.keep({ ends, opened: [], ...await whereTheyAre() });
            await this.ring(ends);
        });
    }

    letGo(): Promise<void> {
        return this.next(async () => {
            if (!this.stance.staying) return;
            await this.keep(null);
            await this.ring(null);
        });
    }

    /** The alarm rang, or the worker has just begun. Chrome loses alarms when it is closed, or loads the extension anew. */
    look(): Promise<void> {
        return this.next(async () => {
            const ends = this.stance.staying?.ends ?? null;
            if (ends !== null && !await chrome.alarms.get(OVER)) await this.ring(ends);
        });
    }

    /** The browser has started. Its tabs have new numbers, and whatever it brought back was open before. */
    restarted(): Promise<void> {
        return this.next(async () => {
            const { staying } = this.stance;
            if (staying) await this.keep({ ...staying, ...await whereTheyAre() });
        });
    }

    /** This tab was opened for the person. Where it arrives first is no distraction. */
    expects(tab: number): void {
        this.expected.add(tab);
    }

    /** A link on the page in one tab opens another tab. */
    opens({ from, tab, address }: Opening): Promise<void> {
        return this.next(async () => {
            const site = siteOf(address);
            if (site && this.stance.staying?.there[from] === site) this.expects(tab);
        });
    }

    arrives({ tab, address, returning }: Arrival): Promise<void> {
        return this.next(async () => {
            const expected = onTheWeb(address) !== null && this.expected.delete(tab);
            const { staying, always } = this.stance;
            if (!staying) return;
            const site = siteOf(address), behind = siteBehind(address);
            const known = site ? staying.there[tab] === site : behind ? staying.held[tab] === behind : !staying.there[tab] && !staying.held[tab];
            if (known) return;
            // Nothing is ever written down about a private window.
            const about = await chrome.tabs.get(tab).catch(() => null);
            if (!about || about.incognito) return;
            const free = site === null || expected || staying.opened.includes(site) || always.includes(site) || await this.ports.free(address);
            if (!free && staying.held[tab] === site) return stepBack(tab);
            if (!free && !returning) {
                await chrome.tabs.update(tab, { url: chrome.runtime.getURL(`${PAGE}?to=${encodeURIComponent(address)}`) });
                return;
            }
            await this.keep({ ...staying, there: changed(staying.there, tab, site), held: changed(staying.held, tab, behind) });
        });
    }

    /** Let them through after all, for as long as this lasts. */
    anyway(address: string): Promise<void> {
        return this.next(async () => {
            const site = siteOf(address), { staying } = this.stance;
            if (!staying || !site) return;
            await this.keep({ ...staying, opened: [...staying.opened, site] });
        });
    }

    /** Always let this site through, or let it wait again. */
    waits(site: string, waits: boolean): Promise<void> {
        return this.next(async () => {
            if (!NAMES.includes(site)) return;
            const { staying, always } = this.stance;
            const others = always.filter((one) => one !== site);
            const now = waits ? others : [...others, site];
            await chrome.storage.local.set({ [ALWAYS]: now });
            this.stance = { staying, always: now };
            if (staying && waits) await this.keep({ ...staying, opened: staying.opened.filter((one) => one !== site) });
            else this.ports.changed(this.stance);
        });
    }

    /** They let go, and the sites they always let through are forgotten as well. Throws if it could not be erased. */
    forget(): Promise<void> {
        return this.turns.surely(async () => {
            await this.open().catch(() => undefined);
            await chrome.storage.local.remove([STAYING, ALWAYS]);
            this.stance = { staying: null, always: [] };
            this.ports.changed(this.stance);
            await this.ring(null);
        });
    }

    /**
     * Chrome closes our pages when it loads the extension anew. Each of them
     * stands in a tab with a past, so all of them go back to it first.
     */
    async makeWay(): Promise<void> {
        const ours = async () => chrome.tabs.query({ url: `${chrome.runtime.getURL(PAGE)}*` });
        for (const { id } of await ours()) if (id !== undefined) await stepBack(id);
        for (let tries = 0; tries < 20 && (await ours()).length > 0; tries += 1) await new Promise((resolve) => { setTimeout(resolve, 100); });
    }

    // -- internals -----------------------------------------------------------------

    private get isOver(): boolean {
        const ends = this.stance.staying?.ends ?? null;
        return ends !== null && this.ports.now() >= ends;
    }

    private async keep(staying: Staying | null): Promise<void> {
        await (staying ? chrome.storage.local.set({ [STAYING]: staying }) : chrome.storage.local.remove(STAYING));
        this.stance = { ...this.stance, staying };
        this.ports.changed(this.stance);
    }

    private async ring(at: number | null): Promise<void> {
        if (at === null) await chrome.alarms.clear(OVER);
        else await chrome.alarms.create(OVER, { when: at });
    }

    private next(work: () => Promise<void>): Promise<void> {
        return this.turns.next(async () => {
            await this.open();
            // After the Mac has slept, somebody may be quicker than the alarm.
            if (this.isOver) await this.keep(null);
            await work();
        });
    }
}

/**
 * Our page is left with the browser's own Back, or the site was asked for once
 * more. Either way the site is not where they are to end up, and one step
 * further back they are where they were.
 */
async function stepBack(tab: number): Promise<void> {
    await chrome.tabs.goBack(tab).catch(() => leave(tab));
}

/** A tab that came from nowhere is closed. */
export async function leave(tab: number): Promise<void> {
    const { windowId } = await chrome.tabs.get(tab);
    const alone = (await chrome.tabs.query({ windowId })).length === 1;
    // Closing the last tab would close the window.
    await (alone ? chrome.tabs.update(tab, { url: "chrome://newtab/" }) : chrome.tabs.remove(tab));
}

/** The site our page stands in for, if this is our page. */
function siteBehind(address: string): string | null {
    return address.startsWith(chrome.runtime.getURL(PAGE)) ? siteOf(new URL(address).searchParams.get("to") ?? undefined) : null;
}

async function whereTheyAre(): Promise<Pick<Staying, "there" | "held">> {
    const tabs = (await chrome.tabs.query({})).filter((tab) => !tab.incognito);
    const by = (read: (address: string) => string | null): Tabs => Object.fromEntries(tabs.flatMap(({ id, url }) => {
        const site = url === undefined ? null : read(url);
        return id !== undefined && site ? [[String(id), site]] : [];
    }));
    return { there: by(siteOf), held: by(siteBehind) };
}

function changed(tabs: Tabs, tab: number, site: string | null): Tabs {
    const { [tab]: _, ...others } = tabs;
    return site ? { ...others, [tab]: site } : others;
}
