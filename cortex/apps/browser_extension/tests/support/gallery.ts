/**
 * Our pages in a plain browser, in any state one likes. What Chrome gives to an
 * extension is written into the page before it starts, so there is no worker
 * and nothing that could change behind one's back.
 */
import path from "node:path";
import { type Browser, type BrowserContext, chromium, type Frame, type Page } from "playwright-core";
import { DAY, type DayView, NEW_TAB, type Site, type Snapshot, SNAPSHOT, UNKNOWN } from "../../between/snapshot";
import { NAMES } from "../../worker/focus/sites";
import { BUILT } from "./browser";
import { dayNamed, GOAL, momentOf, suggestionNamed, ZONE } from "./documents";
import { newFolder, throwAway } from "./folder";
import { named } from "./program";

const SITE = "http://cortex.test";

export type PageName = "popup" | "newtab" | "setup" | "away";

export interface Look {
    readonly page: PageName;
    readonly ui?: Partial<Snapshot>;
    /** A day of the contract, or none yet. */
    readonly day?: string | null;
    /** What is different about it. */
    readonly change?: Partial<DayView>;
    /** A suggestion of the contract. */
    readonly suggestion?: string;
    readonly dark?: boolean;
    readonly width?: number;
    readonly height?: number;
    /** What the page was opened with. */
    readonly search?: string;
    /** The day's line has drawn itself already. */
    readonly drawn?: boolean;
    /** The clock runs, and the day is today. For everything that is counted. */
    readonly running?: DayView;
}

interface Given { readonly session: object; readonly local: object; readonly drawn: string | null }

/** Every site, each of them as it is said here, or waiting. */
export const sites = (exceptions: Readonly<Record<string, Site["waits"]>> = {}): readonly Site[] => NAMES.map((name) => ({ name, waits: exceptions[name] ?? "yes" }));

export class Gallery {
    private readonly contexts: BrowserContext[] = [];

    private constructor(private readonly browser: Browser, private readonly home: string) {}

    static async open(): Promise<Gallery> {
        const executablePath = named();
        // Its home is thrown away with it, so it finds nothing of whoever runs the tests.
        const home = newFolder("gallery");
        const browser = await chromium.launch({ headless: true, env: { ...process.env, HOME: home, CFFIXED_USER_HOME: home }, ...(executablePath ? { executablePath } : {}) });
        return new Gallery(browser, home);
    }

    async show(look: Look): Promise<Page> {
        const { page: name, ui = {}, day = "two Macs", change = {}, suggestion, dark = false, search = "", drawn = true, running } = look;
        const shown = running ?? (day === null ? null : { ...dayNamed(day), ...change });
        const context = await this.browser.newContext({
            viewport: { width: look.width ?? (name === "popup" ? 360 : 1_280), height: look.height ?? (name === "popup" ? 600 : 800) },
            deviceScaleFactor: 2, colorScheme: dark ? "dark" : "light", timezoneId: ZONE, locale: "en-GB",
        });
        this.contexts.push(context);
        context.setDefaultTimeout(10_000);
        await context.route(`${SITE}/**`, (route) => route.fulfill({ path: path.join(BUILT, new URL(route.request().url()).pathname) }));
        await context.addInitScript(pretend, {
            session: {
                [SNAPSHOT]: {
                    ...UNKNOWN, link: "up", hide_words: false, sites: sites(), waiting: "Eleven sites wait.",
                    ...(suggestion ? { suggestion: { ...suggestionNamed(suggestion), ...(running ? { ends: null } : {}) } } : {}), ...ui,
                } satisfies Snapshot,
            },
            local: { [NEW_TAB]: true, ...(shown ? { [DAY]: shown } : {}) },
            drawn: drawn ? shown?.day ?? null : null,
        } satisfies Given);
        const page = await context.newPage();
        if (!running) await page.clock.setFixedTime(shown ? momentOf(shown) : momentOf(dayNamed("two Macs")));
        page.on("pageerror", (error) => { throw error; });
        await page.goto(`${SITE}/${name}.html${search}`);
        await page.locator("#app > *").first().waitFor();
        await page.evaluate(() => document.fonts.ready);
        return page;
    }

    async close(): Promise<void> {
        await this.browser.close();
        await throwAway(this.home);
    }

    /** Close what was shown so far. */
    async clear(): Promise<void> {
        for (const context of this.contexts.splice(0)) await context.close();
    }
}

/** What the page has said to the worker, but for that it is open. */
export const told = (page: Page): Promise<unknown[]> =>
    page.evaluate(() => (globalThis as unknown as { told: { type: string }[] }).told.filter(({ type }) => type !== "look"));

/** The worker writes something new. */
export const writes = (page: Page | Frame, area: "session" | "local", values: object): Promise<void> =>
    page.evaluate(([where, what]) => chrome.storage[where as "session" | "local"].set(what as object), [area, values] as const);

/** Runs in the page. */
function pretend({ session, local, drawn }: Given): void {
    const listeners: ((changes: object, area: string) => void)[] = [];
    const area = (name: string, values: Record<string, unknown>) => ({
        get: (names: string | string[]) => Promise.resolve(Object.fromEntries([names].flat().filter((one) => one in values).map((one) => [one, values[one]]))),
        set: (changed: Record<string, unknown>) => {
            Object.assign(values, changed);
            const changes = Object.fromEntries(Object.entries(changed).map(([one, newValue]) => [one, { newValue }]));
            for (const listener of listeners) listener(changes, name);
            return Promise.resolve();
        },
    });
    if (drawn) localStorage.setItem("drawn", drawn);
    const told: unknown[] = [];
    Object.assign(globalThis, {
        told,
        chrome: {
            storage: { session: area("session", session as never), local: area("local", local as never), onChanged: { addListener: (listener: never) => { listeners.push(listener); } } },
            runtime: { sendMessage: (message: unknown) => { told.push(message); return Promise.resolve(true); }, getURL: (page: string) => `/${page}` },
            tabs: { getCurrent: () => Promise.resolve({ id: 1 }), update: () => Promise.resolve({}), create: () => Promise.resolve({}) },
        },
    });
}

// -- every state there is -------------------------------------------------------------------

export const LINKS = ["unknown", "starting", "stopping", "down", "unlinked", "refused", "outdated"] as const;
export const STAYING: Partial<Snapshot> = { stay: { until: "16:20", ends: 1_797_952_800_000 }, waiting: "Eleven sites wait until 16:20." };
/** As many letters as a goal may have, in words of a usual length. */
export const LONGEST = "Rewrite the section on failure models so that a reader who has never seen a fencing token understands why it is needed, and then draw the picture of the two clocks once more with the labels in place now";
export const LONGEST_CHINESE = "把分布式系统那一章写完并且把参考文献再检查一遍然后重新画那一张没有画完的图让从来没有见过令牌的读者也能明白为什么需要它".repeat(4).slice(0, 200);

/** An evening about a file with a name as long as they get, and about one with a Chinese name. */
const evening = (place: string, note: string | null = null): Look["change"] => ({
    told: ["The longest piece was two hours forty-seven, from 14:20.", "Two problems on LeetCode for one hour fifty-five, from 17:05."],
    begin: { id: "file", title: `Begin tomorrow at ${place}`, note: note === null ? null : `Tomorrow begins at ${place}.` },
});
const DEEP = "cortex/services/presentation/suggestion_transactions.py, line 1212", HAN = "把分布式系统那一章写完并且把参考文献再检查一遍.md, line 88";

export interface State extends Look {
    readonly name: string;
    /** What somebody has pressed since. */
    readonly presses?: readonly string[];
}

export const VIDEO = `?to=${encodeURIComponent("https://www.youtube.com/watch?v=1")}`;

export function states(days: readonly string[], suggestions: readonly string[]): readonly State[] {
    const popup = (name: string, more: Omit<State, "name" | "page">): State => ({ name: `popup, ${name}`, page: "popup", ...more });
    const newtab = (name: string, more: Omit<State, "name" | "page">): State => ({ name: `new tab, ${name}`, page: "newtab", ...more });
    const setup = (name: string, more: Omit<State, "name" | "page">): State => ({ name: `setup, ${name}`, page: "setup", ...more });
    const away = (name: string, more: Omit<State, "name" | "page">): State => ({ name: `away, ${name}`, page: "away", search: VIDEO, ui: STAYING, ...more });
    const unsaid = { hide_words: true } as const;
    const some = { sites: sites({ YouTube: "never", Reddit: "once" }), waiting: "Nine sites wait until 16:20." };
    return [
        ...days.map((day) => popup(day, { day })),
        ...suggestions.map((suggestion) => popup(`suggestion ${suggestion}`, { suggestion })),
        popup("suggestion with its reasons", { suggestion: "proposed", presses: ["Why this?"] }),
        ...LINKS.map((link) => popup(link, { ui: { link, ...(link === "unknown" ? unsaid : {}) } })),
        popup("did not start", { ui: { link: "down", trouble: "start" } }),
        popup("did not stop", { ui: { link: "down", trouble: "stop" } }),
        popup("did not come forward", { ui: { link: "refused", trouble: "open" } }),
        popup("staying", { ui: STAYING }),
        popup("staying, and quiet", { day: "quiet", ui: STAYING }),
        popup("staying, without Cortex", { ui: { ...STAYING, link: "down" } }),
        popup("staying, with a suggestion", { ui: STAYING, suggestion: "proposed" }),
        popup("staying, while others look on", { day: "screen shared", ui: { ...STAYING, ...unsaid } }),
        popup("the words of a day that others may not read", { ui: unsaid }),
        popup("the evening, with long names", { day: "day ended", change: evening(DEEP) }),
        popup("the evening, with long names, once that is settled", { day: "tomorrow is set", change: evening(DEEP, "") }),
        popup("the evening, with a Chinese name", { day: "day ended", change: evening(HAN) }),
        popup("which sites wait", { ui: { ...STAYING, ...some }, presses: ["Nine sites wait until 16:20."] }),
        popup("which sites would wait", { presses: ["Stay on this", "Eleven sites wait."] }),
        popup("choosing a pause", { presses: ["Pause"] }),
        popup("choosing how long to stay", { presses: ["Stay on this"] }),
        popup("writing the goal", { presses: [GOAL] }),
        popup("writing the first goal", { day: "no goal", presses: ["Working since 13:58."] }),
        popup("before the first day", { day: null }),
        popup("the longest goal", { change: { title: LONGEST } }),
        popup("the longest Chinese goal, staying", { change: { title: LONGEST_CHINESE }, ui: { ...STAYING, ...some }, presses: ["Nine sites wait until 16:20."] }),

        ...days.map((day) => newtab(day, { day })),
        newtab("unknown", { ui: { link: "unknown", ...unsaid } }),
        newtab("a long goal, narrow", { day: "a long goal", width: 420, height: 800 }),
        newtab("the longest Chinese goal", { change: { title: LONGEST_CHINESE } }),
        newtab("the longest Chinese goal, small", { change: { title: LONGEST_CHINESE }, width: 500, height: 400 }),
        newtab("three Macs, narrow", { day: "three Macs", width: 420, height: 800 }),
        newtab("a long goal, low", { day: "a long goal", width: 1_024, height: 600 }),
        newtab("two Macs, wide", { width: 2_560, height: 1_300 }),
        newtab("day ended, low", { day: "day ended", width: 1_024, height: 600 }),
        newtab("day ended, narrow", { day: "day ended", width: 420, height: 800 }),
        newtab("the evening, with long names", { day: "day ended", change: evening(DEEP) }),
        newtab("the evening, with long names, narrow", { day: "day ended", change: evening(DEEP), width: 420, height: 800 }),
        newtab("the evening, with a Chinese name, once that is settled, narrow", { day: "tomorrow is set", change: evening(HAN, ""), width: 420, height: 800 }),
        newtab("screen shared, narrow", { day: "screen shared", width: 420, height: 800 }),
        newtab("the words of a day that others may not read", { ui: unsaid }),
        newtab("down, after the day has ended", { day: "tomorrow is set", ui: { link: "down" } }),
        newtab("down", { ui: { link: "down" } }),
        newtab("down, without a goal", { day: "no goal", ui: { link: "down" } }),
        newtab("unlinked, before the first day", { day: null, ui: { link: "unlinked" } }),
        newtab("choosing a pause", { presses: ["Pause"] }),

        ...LINKS.map((link) => setup(link, { ui: { link }, day: null })),
        setup("connected", {}),
        setup("connected, and paused", { day: "paused" }),
        setup("down, narrow", { ui: { link: "down" }, day: null, width: 420, height: 900 }),

        away("waits", {}),
        away("waits, without a goal or an end", { day: "no goal", ui: { stay: { until: "", ends: null } } }),
        away("waits, with a long goal", { day: "a long goal" }),
        ...([[1_280, 700], [1_440, 789], [1_024, 600], [1_280, 560], [420, 800]] as const).flatMap(([width, height]) => [
            away(`waits, with the longest goal, ${width} by ${height}`, { change: { title: LONGEST }, width, height }),
            away(`waits, with the longest Chinese goal, ${width} by ${height}`, { change: { title: LONGEST_CHINESE }, width, height }),
        ]),
        away("waits, with a Chinese goal, narrow", { day: "a Chinese goal", width: 420, height: 800 }),
        away("waits, while others look on", { ui: { ...STAYING, ...unsaid } }),
        away("no longer waits", { ui: {} }),
        away("paused", { day: "paused", ui: {} }),
        away("let through", { ui: { ...STAYING, ...some } }),
        away("unknown", { ui: { link: "unknown", ...unsaid } }),
        away("opened by itself", { search: "" }),
    ];
}
