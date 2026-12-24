/**
 * How far the person got on the pages of the learning sites, so that they can go
 * on there. Kept on this Mac: two hundred pages, for ninety days. Cortex hears of
 * the latest ones when it comes, and then once a minute at most.
 *
 * Nothing is measured while Cortex is paused, or not there. The scripts on the sites do
 * not know that: each adds up a visit from its beginning. So a visit counts only if it
 * began after Cortex wanted to hear of any, and whoever is told that it does not count
 * begins another one.
 */
import type { ActivitySummary } from "@shared/generated/cortex_schemas";
import { fieldsOf } from "@shared/wire/envelope";
import { isIn, type Span } from "@shared/wire/forget";
import type { Place, Reading } from "../../between/messages";
import { nameOf, onTheWeb, parse } from "../address";
import * as disk from "../disk";
import { once } from "../once";
import { Turns } from "../turns";
import { cleanAddress, cleanTitle } from "./clean";

/** One page, over all visits. */
interface Page {
    readonly site: string;
    readonly what: Reading["what"];
    readonly title: string;
    readonly url: string;
    readonly place: Place;
    /** Seconds in front, over all visits. */
    readonly seconds: number;
    /** The latest visit: when it began and how long it was so far. */
    readonly visit: { readonly since: number; readonly seconds: number };
    /** How far they ever got, in percent. */
    readonly furthest: number;
    readonly last: number;
}

type Pages = Readonly<Record<string, Page>>;

/** One page, as Cortex hears of it. */
type Told = ActivitySummary;

interface Ports {
    /** Tell Cortex, if it is there. Whenever it comes, it is told anyway. */
    readonly say: (activities: readonly Told[]) => void;
    readonly now: () => number;
}

const READINGS = "readings";
const MOST = 200;
const FORGET_MS = 90 * 24 * 60 * 60_000;
/** Somebody who is still where they were is written down no more often than this. */
const STILL_MS = 15_000;
/** From here on somebody is done with a page: what follows are credits and comments. */
export const DONE = 95;
/** Cortex offers a handful of them at most. */
const MOST_TOLD = 10;
const TELL_MS = 60_000;

export class Readings {
    private pages: Pages = {};
    /** Since when Cortex wants to hear of it. Null while it does not. */
    private wantedSince: number | null = null;
    private told = Number.NEGATIVE_INFINITY;
    private readonly turns = new Turns("a place on a page was not kept");
    private readonly open = once(async () => {
        this.pages = ((await disk.read(READINGS))[READINGS] as Pages | undefined) ?? {};
    });

    constructor(private readonly ports: Ports) {}

    /** Cortex can hear us. */
    met(): Promise<void> {
        void this.lapse();
        return this.next(async () => { this.tell(); });
    }

    /** Let go of what is too old, also if nobody learns anything any more. */
    lapse(): Promise<void> {
        return this.next(async () => {
            const left = tidy(this.pages, this.ports.now());
            if (Object.keys(left).length === Object.keys(this.pages).length) return;
            await disk.write({ [READINGS]: left });
            this.pages = left;
        });
    }

    /** Whether Cortex is there, and not paused. */
    wants(yes: boolean): void {
        if (yes !== (this.wantedSince !== null)) this.wantedSince = yes ? this.ports.now() : null;
    }

    /** Whether a visit that began at this moment counts. If the clock was set back since, nobody can tell, and it does. */
    counts(since: unknown): boolean {
        const from = this.wantedSince;
        return from !== null && (from > this.ports.now() || (typeof since === "number" && since >= from));
    }

    /**
     * Take a report from a page of this origin. It comes out of a web page, so
     * nothing in it is believed unseen, and it can only be about a page beside it.
     * False if its visit does not count.
     */
    async take(report: unknown, origin: string | undefined): Promise<boolean> {
        const reading = read(report);
        if (!this.counts(reading?.since)) return false;
        await this.next(async () => {
            const now = this.ports.now();
            if (!reading || parse(reading.url)?.origin !== origin) return;
            const name = nameOf(reading.url), before = this.pages[name];
            if (before && now - before.last < STILL_MS && isStill(before, reading)) return;
            const next = tidy({ ...this.pages, [name]: merge(before, reading, now) }, now);
            await disk.write({ [READINGS]: next });
            this.pages = next;
            if (performance.now() - this.told >= TELL_MS) this.tell();
        });
        return true;
    }

    /** Know nothing of it any more, or of no page that they were on last on one of these days. */
    forget(days: readonly Span[] | null = null): Promise<void> {
        return this.turns.surely(async () => {
            if (days === null) {
                // Whoever is reading it at this moment would bring it back.
                await this.open().catch(() => undefined);
                this.pages = {};
                return;
            }
            await this.open();
            const left = Object.fromEntries(Object.entries(this.pages).filter(([, { last }]) => !isIn(days, last)));
            await disk.write({ [READINGS]: left });
            this.pages = left;
        });
    }

    /** What is known about the page at this address. */
    async about(address: string): Promise<{ readonly detail: string; readonly done: boolean } | null> {
        await this.open();
        const page = this.pages[nameOf(address)];
        return page ? { detail: wordsFor(page.place), done: page.furthest >= DONE } : null;
    }

    /** The latest pages first. */
    private tell(): void {
        const latest = Object.entries(this.pages)
            .sort(([, one], [, other]) => other.last - one.last)
            .slice(0, MOST_TOLD)
            .map(([name, page]): Told => ({
                content_id: name,
                platform: page.site,
                content_type: page.what,
                title: page.title,
                url: placeOf(page),
                position_description: wordsFor(page.place),
                duration_spent_s: Math.round(page.seconds),
                last_visited: page.last,
                completion_pct: Math.round(page.furthest),
            }));
        this.ports.say(latest);
        this.told = performance.now();
    }

    private next(work: () => Promise<void>): Promise<void> {
        return this.turns.next(async () => {
            await this.open();
            await work();
        });
    }
}

// -- one page ------------------------------------------------------------------------

function merge(before: Page | undefined, reading: Reading, now: number): Page {
    const { site, what, title, url, place, seconds, since, done } = reading;
    const earlier = !before ? 0 : before.visit.since === since ? before.seconds - before.visit.seconds : before.seconds;
    return {
        site, what, title: title || (before?.title ?? ""), url, place,
        seconds: earlier + seconds, visit: { since, seconds },
        furthest: Math.max(before?.furthest ?? 0, done ? 100 : percentOf(place)), last: now,
    };
}

/** The same visit, at the same place, and no more finished than before. */
function isStill(before: Page, { since, place, done }: Reading): boolean {
    return before.visit.since === since && JSON.stringify(before.place) === JSON.stringify(place) && !(done && before.furthest < 100);
}

function tidy(pages: Pages, now: number): Pages {
    return Object.fromEntries(Object.entries(pages)
        .filter(([, page]) => now - page.last < FORGET_MS)
        .sort(([, one], [, other]) => other.last - one.last)
        .slice(0, MOST));
}

function percentOf(place: Place): number {
    switch (place.kind) {
        case "scroll": return place.percent;
        case "video":
        case "cell": return place.of > 0 ? 100 * place.at / place.of : 0;
        case "open": return 0;
    }
}

/** For the end of a line, in figures: "29 min left". */
export function wordsFor(place: Place): string {
    switch (place.kind) {
        case "video": {
            const minutes = Math.round((place.of - place.at) / 60);
            const hours = Math.floor(minutes / 60);
            if (minutes < 1) return "nearly over";
            return hours > 0 ? `${hours} h ${String(minutes % 60).padStart(2, "0")} left` : `${minutes} min left`;
        }
        case "scroll": return `${Math.round(place.percent)}% read`;
        case "cell": return `cell ${place.at} of ${place.of}`;
        case "open": return "";
    }
}

/** An address that leads back to the very place, where a site has such addresses. */
function placeOf({ url: address, place }: Page): string {
    const url = onTheWeb(address);
    if (!url || place.kind !== "video" || !/(?:youtube\.com|youtu\.be|bilibili\.com)$/.test(url.hostname)) return address;
    url.searchParams.set("t", String(Math.floor(place.at)));
    return url.href;
}

// -- what a web page may say ------------------------------------------------------------

const WHAT: ReadonlySet<unknown> = new Set<Reading["what"]>(["video", "course_lecture", "article", "code_problem", "notebook", "slides"]);

function read(report: unknown): Reading | null {
    const { site, what, title, url, place, seconds, since, done } = fieldsOf(report);
    const address = typeof url === "string" ? cleanAddress(url) : null;
    const at = readPlace(place);
    if (!address || !at || !WHAT.has(what)) return null;
    return {
        site: cleanTitle(site, 40), what: what as Reading["what"], title: cleanTitle(title), url: address,
        place: at, seconds: between(seconds, 0, 86_400), since: between(since, 0, Number.MAX_SAFE_INTEGER),
        done: done === true,
    };
}

function readPlace(value: unknown): Place | null {
    const { kind, at, of, percent } = fieldsOf(value);
    if (kind === "video" || kind === "cell") {
        const end = between(of, 0, 1_000_000);
        return { kind, at: between(at, 0, end), of: end };
    }
    if (kind === "scroll") return { kind, percent: between(percent, 0, 100) };
    return kind === "open" ? { kind } : null;
}

function between(value: unknown, least: number, most: number): number {
    return typeof value === "number" && Number.isFinite(value) ? Math.min(most, Math.max(least, value)) : least;
}
