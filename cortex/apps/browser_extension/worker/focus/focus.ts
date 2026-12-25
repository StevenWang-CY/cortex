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
import type { Span } from "@shared/wire/forget";
import { onTheWeb } from "../address";
import * as disk from "../disk";
import { once } from "../once";
import { Turns } from "../turns";
import { meant, NAMES, siteOf } from "./sites";

/** What is remembered while somebody stays. */
export interface Staying {
    /** Unknown if it began before this was written down. */
    readonly since?: number;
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
    /** Sites that wait besides those everybody knows, because the person has named them. */
    readonly own: readonly string[];
}

/** A tab has got somewhere. */
export interface Arrival {
    readonly tab: number;
    readonly address: string;
    /** It was there before: with the browser's Back or Forward, reloaded, or brought back. */
    readonly returning: boolean;
    /** The page that was there has sent it on, without anybody's doing. */
    readonly sent: boolean;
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
const OWN = "own_sites";
export const OVER = "stay-over";
const PAGE = "away.html";

export class Focus {
    private stance: Stance = { staying: null, always: [], own: [] };
    /** Tabs that were opened for a page the person has agreed to, or from a page they are on. They may still be on their way, or already there. */
    private readonly expected = new Map<number, "on its way" | "there">();
    private readonly turns = new Turns("staying on it went wrong");
    private readonly open = once(async () => {
        const { [STAYING]: staying, [ALWAYS]: always, [OWN]: own } = await disk.read(STAYING, ALWAYS, OWN);
        this.stance = {
            staying: (staying as Staying | undefined) ?? null, always: (always as readonly string[] | undefined) ?? [], own: (own as readonly string[] | undefined) ?? [],
        };
    });

    constructor(private readonly ports: Ports) {}

    /** What is remembered from before. Throws if it cannot be read: that is not the same as nothing. */
    async now(): Promise<Stance> {
        await this.open();
        return this.stance;
    }

    /** Whether a site draws them away, if they have said so: one they have named does, and one they always let through does not. */
    async draws(address: string | undefined): Promise<boolean | null> {
        const { always, own } = await this.now().catch((): Pick<Stance, "always" | "own"> => ({ always: [], own: [] }));
        const site = siteOf(address, own);
        if (site === null) return null;
        return always.includes(site) ? false : own.includes(site) || null;
    }

    /** Zero minutes: until they let go. */
    stay(minutes: number): Promise<void> {
        return this.next(async () => {
            const ends = minutes > 0 ? this.ports.now() + minutes * 60_000 : null;
            await this.letGoOfOwn();
            await this.keep({ since: this.ports.now(), ends, opened: [], ...await whereTheyAre(this.stance.own) });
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

    /** The browser has started, or goes on without our pages. Whatever is open now was open before. */
    restarted(): Promise<void> {
        return this.next(async () => {
            const { staying } = this.stance;
            if (staying) await this.keep({ ...staying, ...await whereTheyAre(this.stance.own) });
        });
    }

    /** This tab was opened for the person. Where it arrives first is no distraction, nor is any page that one sends it on to. */
    expects(tab: number): void {
        this.expected.set(tab, "on its way");
    }

    /** A link on the page in one tab opens another tab. */
    opens({ from, tab, address }: Opening): Promise<void> {
        return this.next(async () => {
            const site = siteOf(address, this.stance.own);
            if (site && this.stance.staying?.there[from] === site) this.expects(tab);
        });
    }

    arrives({ tab, address, returning, sent }: Arrival): Promise<void> {
        return this.next(async () => {
            const expected = onTheWeb(address) !== null && this.isExpected(tab, sent);
            const { staying, always, own } = this.stance;
            if (!staying) return;
            const site = siteOf(address, own), behind = siteBehind(address, own);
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
            const { staying, own } = this.stance, site = siteOf(address, own);
            if (!staying || !site) return;
            await this.keep({ ...staying, opened: [...staying.opened, site] });
        });
    }

    /** Always let this site through, or let it wait again. */
    waits(site: string, waits: boolean): Promise<void> {
        return this.next(async () => {
            const { staying, always, own } = this.stance;
            if (!NAMES.includes(site) && !own.includes(site)) return;
            const others = always.filter((one) => one !== site);
            const now = waits ? others : [...others, site];
            await disk.write({ [ALWAYS]: now });
            this.stance = { ...this.stance, always: now };
            if (staying && waits) await this.keep({ ...staying, opened: staying.opened.filter((one) => one !== site) });
            else this.ports.changed(this.stance);
        });
    }

    /** One more site waits from now on. False if nobody can tell which one is meant. */
    async another(typed: string): Promise<boolean> {
        const site = meant(typed);
        if (site === null) return false;
        await this.next(async () => {
            const { staying, own } = this.stance;
            if (NAMES.includes(site) || own.includes(site)) return;
            await disk.write({ [OWN]: [...own, site] });
            this.stance = { ...this.stance, own: [...own, site] };
            // Whoever is on it at this moment is not sent away from there.
            if (staying) await this.keep({ ...staying, ...await whereTheyAre(this.stance.own) });
            else this.ports.changed(this.stance);
        });
        await this.waits(site, true);
        return true;
    }

    /**
     * They let go, and the sites they always let through are forgotten as well, and those they have named. If it is
     * about some days only, a stay that goes on begins anew: where they went anyway is forgotten. What they have
     * named they have chosen, and that has no date.
     */
    forget(days: readonly Span[] | null = null): Promise<void> {
        return this.turns.surely(async () => {
            if (days !== null) {
                await this.open();
                const { staying } = this.stance, now = this.ports.now();
                if (staying && days.some(([first, until]) => (staying.since ?? 0) < until && first <= now)) await this.keep({ ...staying, since: now, opened: [] });
                return;
            }
            await this.open().catch(() => undefined);
            this.stance = { staying: null, always: [], own: [] };
            this.ports.changed(this.stance);
            await this.ring(null);
        });
    }

    /**
     * Chrome closes our pages when it loads the extension anew. Each of them
     * stands in a tab with a past, so all of them go back to it first. The next
     * worker has to know that they are gone.
     */
    async makeWay(): Promise<void> {
        const ours = async () => chrome.tabs.query({ url: `${chrome.runtime.getURL(PAGE)}*` });
        for (const { id } of await ours()) if (id !== undefined) await stepBack(id);
        for (let tries = 0; tries < 20 && (await ours()).length > 0; tries += 1) await new Promise((resolve) => { setTimeout(resolve, 100); });
        await this.restarted();
    }

    // -- internals -----------------------------------------------------------------

    /** Whether the person has agreed to what arrives in this tab. That holds until they go on from there. */
    private isExpected(tab: number, sent: boolean): boolean {
        const expected = this.expected.get(tab);
        if (expected === "on its way" || (expected === "there" && sent)) this.expected.set(tab, "there");
        else this.expected.delete(tab);
        return this.expected.has(tab);
    }

    private get isOver(): boolean {
        const ends = this.stance.staying?.ends ?? null;
        return ends !== null && this.ports.now() >= ends;
    }

    private async keep(staying: Staying | null): Promise<void> {
        await disk.write({ [STAYING]: staying ?? undefined });
        this.stance = { ...this.stance, staying };
        this.ports.changed(this.stance);
    }

    /**
     * A site of their own that they let through stays in the list until they begin anew, for whoever has
     * pressed on the wrong one. After that nobody has to look at it any more.
     */
    private async letGoOfOwn(): Promise<void> {
        const { own, always } = this.stance, stays = (site: string) => !(own.includes(site) && always.includes(site));
        if (own.every(stays)) return;
        const left = { own: own.filter(stays), always: always.filter(stays) };
        await disk.write({ [OWN]: left.own, [ALWAYS]: left.always });
        this.stance = { ...this.stance, ...left };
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
function siteBehind(address: string, own: readonly string[]): string | null {
    return address.startsWith(chrome.runtime.getURL(PAGE)) ? siteOf(new URL(address).searchParams.get("to") ?? undefined, own) : null;
}

async function whereTheyAre(own: readonly string[]): Promise<Pick<Staying, "there" | "held">> {
    const tabs = (await chrome.tabs.query({})).filter((tab) => !tab.incognito);
    const by = (read: typeof siteBehind): Tabs => Object.fromEntries(tabs.flatMap(({ id, url }) => {
        const site = url === undefined ? null : read(url, own);
        return id !== undefined && site ? [[String(id), site]] : [];
    }));
    return { there: by(siteOf), held: by(siteBehind) };
}

function changed(tabs: Tabs, tab: number, site: string | null): Tabs {
    const { [tab]: _, ...others } = tabs;
    return site ? { ...others, [tab]: site } : others;
}
