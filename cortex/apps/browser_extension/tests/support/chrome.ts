/**
 * A browser made of memory, for the tests that need no real one: what the
 * extension uses of `chrome`, and no more. `tests/browser/facts.spec.ts` holds
 * it to the way the real one behaves.
 *
 * What a person does has a method here. What the extension calls goes through
 * `around`, so a test can let any call fail, take its time, or be the last one.
 */
import { vi } from "vitest";

type Values = Readonly<Record<string, unknown>>;
type Changes = Record<string, { oldValue?: unknown; newValue?: unknown }>;

export const ID = "khbaagicippibonmgcnhpbagjloilknd";
const OURS = `chrome-extension://${ID}/`;

/** Something the browser tells whoever listens. */
export class Event<Args extends unknown[]> {
    private readonly listeners = new Set<(...args: Args) => unknown>();
    /** It was listened to once, so the browser starts the worker for it. */
    private wanted = false;

    /** `asleep` keeps what happens until there is a worker again. */
    constructor(private readonly asleep: (deliver: () => void) => void = () => undefined) {}

    readonly addListener = (listener: (...args: Args) => unknown): void => {
        this.listeners.add(listener);
        this.wanted = true;
    };
    readonly removeListener = (listener: (...args: Args) => unknown): void => { this.listeners.delete(listener); };

    happens(...args: Args): void {
        if (this.listeners.size > 0) for (const listener of [...this.listeners]) listener(...args);
        else if (this.wanted) this.asleep(() => { for (const listener of [...this.listeners]) listener(...args); });
    }

    get heard(): number { return this.listeners.size; }
    /** The worker has ended, and its listeners with it. */
    forget(): void { this.listeners.clear(); }
}

/** One end of a line between a page, or a script on a site, and the worker. */
export class Line {
    readonly onDisconnect = new Event<[Line]>();
    private other: Line | null = null;

    private constructor(readonly name: string, readonly sender: { readonly id: string; readonly url: string }) {}

    /** Both ends of a new one. */
    static between(name: string, url: string): readonly [here: Line, there: Line] {
        const [here, there] = [new Line(name, { id: ID, url }), new Line(name, { id: ID, url })];
        [here.other, there.other] = [there, here];
        return [here, there];
    }

    /** Whoever ends it is not told so. */
    readonly disconnect = (): void => {
        const { other } = this;
        if (!other) return;
        this.other = other.other = null;
        other.onDisconnect.happens(other);
    };

    /** Whoever has the other end is gone. */
    breaks(): void {
        if (!this.other) return;
        this.other = this.other.other = null;
        this.onDisconnect.happens(this);
    }

    get open(): boolean { return this.other !== null; }
}

export class Area {
    private readonly kept = new Map<string, string>();
    /** The names of the values that were written, one line for each write. */
    readonly writes: string[] = [];
    /** Who may read it: "TRUSTED_CONTEXTS" leaves out scripts on other people's pages. */
    access = "";

    constructor(private readonly name: "local" | "session", private readonly changed: Event<[Changes, string]>) {}

    readonly get = async (names?: string | readonly string[] | null): Promise<Record<string, unknown>> => {
        const wanted = names === undefined || names === null ? [...this.kept.keys()] : [names].flat();
        return Object.fromEntries(wanted.flatMap((name) => {
            const text = this.kept.get(name);
            return text === undefined ? [] : [[name, JSON.parse(text) as unknown]];
        }));
    };

    readonly set = async (values: Values): Promise<void> => {
        this.writes.push(Object.keys(values).join(" "));
        this.put(Object.entries(values).map(([name, value]) => [name, JSON.stringify(value) as string | undefined] as const));
    };

    readonly remove = async (names: string | readonly string[]): Promise<void> => {
        this.put([names].flat().map((name) => [name, undefined] as const));
    };

    readonly setAccessLevel = async ({ accessLevel }: { readonly accessLevel: string }): Promise<void> => { this.access = accessLevel; };

    readonly clear = async (): Promise<void> => { this.put([...this.kept.keys()].map((name) => [name, undefined] as const)); };

    /** The session is over: the browser was closed, or the extension loaded anew. */
    ends(): void { this.kept.clear(); }

    private put(values: readonly (readonly [string, string | undefined])[]): void {
        const changes: Changes = {};
        for (const [name, text] of values) {
            const before = this.kept.get(name);
            if (before === text) continue;
            if (text === undefined) this.kept.delete(name);
            else this.kept.set(name, text);
            changes[name] = {
                ...(before === undefined ? {} : { oldValue: JSON.parse(before) as unknown }),
                ...(text === undefined ? {} : { newValue: JSON.parse(text) as unknown }),
            };
        }
        if (Object.keys(changes).length > 0) this.changed.happens(changes, this.name);
    }
}

export interface Tab {
    readonly id: number;
    windowId: number;
    readonly incognito: boolean;
    title: string;
    active: boolean;
    /** When it was in front last. A tab that never was is dated by its creation. No two moments are the same. */
    lastAccessed: number;
    /** What somebody does to it without looking at it, from the menu it has. */
    pinned: boolean;
    muted: boolean;
    group: number;
    /** Where it has been, and where in there it is. Nowhere yet: -1. */
    pages: string[];
    at: number;
    /** How it got to each of these pages. */
    ways: How[];
    /** Where it is going, until the site has answered. */
    going: string | undefined;
    /** Places in there that were left before anybody had touched the page. The browser's own Back passes over them. */
    untouched: Set<number>;
    /** Somebody has typed something into this page, and it asks them before it lets itself be closed. */
    asks: boolean;
    /** The question is on the screen. */
    question: { readonly leave: () => void } | null;
    /** Its page is there, but has not loaded yet. */
    loading: boolean;
}

/** What Chrome says when another program is in front: none of its windows is. */
const NO_WINDOW = -1;

/** A link has opened another tab. */
type Led = Pick<chrome.webNavigation.WebNavigationSourceCallbackDetails, "sourceTabId" | "tabId" | "url">;
type How = "link" | "typed" | "reload";
/** A page of a tab, as `webNavigation` tells of it. */
type Shown = Pick<chrome.webNavigation.WebNavigationFramedCallbackDetails, "tabId" | "frameId" | "url">;
type Committed = Pick<chrome.webNavigation.WebNavigationTransitionCallbackDetails, "tabId" | "frameId" | "url">
    & { readonly transitionType: string; readonly transitionQualifiers: readonly string[] };

/** Somebody who has ended never hears an answer. */
const NEVER = new Promise<never>(() => undefined);

export class Chrome {
    /** What has happened while the worker slept. */
    readonly waiting: (() => void)[] = [];
    private readonly asleep = (deliver: () => void): void => { this.waiting.push(deliver); };

    readonly changed = new Event<[Changes, string]>();
    readonly committed = new Event<[Committed]>(this.asleep);
    readonly renamed = new Event<[Shown]>(this.asleep);
    readonly completed = new Event<[Shown]>(this.asleep);
    readonly led = new Event<[Led]>(this.asleep);
    readonly created = new Event<[chrome.tabs.Tab]>(this.asleep);
    readonly activated = new Event<[{ readonly tabId: number; readonly windowId: number }]>(this.asleep);
    readonly updated = new Event<[number, chrome.tabs.OnUpdatedInfo, chrome.tabs.Tab]>(this.asleep);
    readonly focus = new Event<[number]>(this.asleep);
    readonly message = new Event<[unknown, chrome.runtime.MessageSender, (answer: unknown) => void]>(this.asleep);
    readonly connected = new Event<[Line]>(this.asleep);
    readonly alarm = new Event<[{ name: string }]>(this.asleep);
    readonly installed = new Event<[{ reason: string }]>(this.asleep);
    readonly startup = new Event<[]>(this.asleep);
    readonly command = new Event<[string]>(this.asleep);

    readonly local = new Area("local", this.changed);
    readonly session = new Area("session", this.changed);
    readonly tabs: Tab[] = [];
    readonly windows: { readonly id: number; readonly incognito: boolean }[] = [];
    /** The numbers of all tabs the extension has ever opened. */
    readonly opened: number[] = [];
    readonly alarms = new Map<string, { readonly scheduledTime: number; readonly periodInMinutes?: number }>();
    /** What the button in the toolbar shows, and how often it was told so. */
    readonly worn = { icon: "", title: "", times: 0 };
    /** Messages the extension sent to itself, from one of its pages or a script on a site. */
    readonly told: unknown[] = [];
    /** The ends of the lines that pages have to the worker, on the side of the page. */
    readonly lines: Line[] = [];
    /** What the worker, or whoever hears them, answers. */
    answers: (message: unknown) => unknown = () => true;
    /** The native host. Without one, the browser says so. */
    host: ((message: { readonly command: string }, name: string) => unknown) | null = null;
    /** What was asked of it. */
    readonly asked: string[] = [];
    /** The files the extension was loaded from. The app replaces them behind the browser's back. */
    readonly folder = { build: "first", files: ["background.js", "manifest.json", "popup.html"], missing: [] as string[] };
    /** How often the extension was loaded anew. */
    reloads = 0;
    /** Sites take their time to answer. Until `arrives` is called, tabs are only on their way there. */
    slow = false;
    /** Pages take their time to load. Until `loads` is called, they are there but not whole. */
    heavy = false;
    /** The browser does not know that its window can be seen, and dates no visit to a tab. It still tells of them. */
    blind = false;
    /** Where a site sends whoever asks for this address. */
    readonly forwards = new Map<string, string>();

    /** Every call the extension has made, by name. */
    readonly calls: string[] = [];
    /** Around every such call. */
    around: (call: string, work: () => unknown, args: readonly unknown[]) => unknown = (_, work) => work();
    /** The worker is gone. Nothing it has begun comes to an end. */
    over = false;
    /** The tab a page of ours is in, for the one that asks. */
    here: Tab | null = null;

    private numbers = 100;
    private moments = 0;
    /** The window that was used last. */
    private focused = 0;
    /** Another program is in front. */
    private away = false;
    private readonly closed: Tab[] = [];
    /** What was said last about where each tab is. */
    private readonly addresses = new Map<number, string>();

    /** Put it in the place of the real one, for as long as this test lasts. */
    static install(): Chrome {
        const made = new Chrome();
        vi.stubGlobal("chrome", made.seen);
        return made;
    }

    /** Somebody has a line to the worker from now on. Returns their end of it. */
    line(name: string, url: string): Line {
        const [here, there] = Line.between(name, url);
        this.lines.push(here);
        this.connected.happens(there);
        return here;
    }

    // -- trouble -----------------------------------------------------------------------

    /** Until `works` is called, these calls fail. */
    /** `about`: only if the call is about this. */
    refuses(calls: string | RegExp, why = "Tabs cannot be edited right now (user may be dragging a tab).", about: (args: readonly unknown[]) => boolean = () => true): void {
        this.around = (call, work, args) => {
            if ((typeof calls === "string" ? call === calls : calls.test(call)) && about(args)) throw new Error(why);
            return work();
        };
    }

    diskIsFull(): void { this.refuses("storage.local.set", "Resource::kQuotaBytes quota exceeded"); }
    works(): void { this.around = (_, work) => work(); }

    // -- what a person does -----------------------------------------------------------

    /** A new window with one page in it. */
    window(url = "https://example.org/first", { incognito = false } = {}): Tab {
        const window = { id: this.next(), incognito };
        this.windows.push(window);
        return this.open(url, { windowId: window.id });
    }

    /** A new tab, in front unless it is said otherwise: from a link on another page, or empty, and somebody writes an address into it. */
    open(url: string, { active = true, windowId = this.focused, from }: { readonly active?: boolean; readonly windowId?: number; readonly from?: Tab } = {}): Tab {
        const tab = this.add({ windowId, pages: [], at: -1, ways: [] }, active);
        if (active) this.turnTo(windowId);
        if (from) this.led.happens({ sourceTabId: from.id, tabId: tab.id, url });
        this.goes(tab, url, from ? "link" : "typed");
        return tab;
    }

    /** The person goes to a tab. */
    look(tab: Tab): void {
        this.activate(tab);
        this.turnTo(tab.windowId);
    }

    /** The person goes to another program. */
    leaves(): void {
        this.away = true;
        this.focus.happens(NO_WINDOW);
    }

    /** They are back in the window they were in. */
    returns(): void { this.turnTo(this.focused); }

    /** The page calls itself something else now. */
    names(tab: Tab, title: string): void {
        tab.title = title;
        this.updated.happens(tab.id, { title }, this.show(tab));
    }

    /** The page goes on to another address without loading anew. Until it has found a title for that, it keeps the old one. */
    slides(tab: Tab, url: string): void {
        const { title } = tab;
        this.enter(tab, url, "link");
        tab.title = title;
        this.renamed.happens({ tabId: tab.id, frameId: 0, url });
        this.arrived(tab);
    }

    /** The page sends whoever is on it on to another one, without being asked. */
    sends(tab: Tab, url: string): void {
        this.enter(tab, url, "link");
        this.commit(tab, "link", "client_redirect");
    }

    /** Everything on the page is there now. */
    loads(tab: Tab): void {
        tab.loading = false;
        this.updated.happens(tab.id, { status: "complete" }, this.show(tab));
        this.completed.happens({ tabId: tab.id, frameId: 0, url: urlOf(tab) });
    }

    /** The person follows a link, or writes an address. */
    go(tab: Tab, url: string): void { this.goes(tab, url, "link"); }

    /** The site answers, and the tab is there. */
    arrives(tab: Tab): void {
        const { going } = tab;
        if (going === undefined) throw new Error("this tab is not on its way anywhere");
        tab.going = undefined;
        this.put(tab, going, "link");
    }

    /** The browser's own Back. Where there is nowhere to go, the button is grey. */
    back(tab: Tab): boolean {
        for (let place = tab.at - 1; place >= 0; place -= 1) {
            if (tab.untouched.has(place)) continue;
            this.turn(tab, place - tab.at);
            return true;
        }
        return false;
    }

    /** So many steps in the history, as a page can take them, or somebody who chooses from the list behind the button. */
    turn(tab: Tab, by: number): void {
        if (tab.pages[tab.at + by] === undefined) return;
        tab.at += by;
        this.commit(tab, tab.ways[tab.at] ?? "link", "forward_back");
    }

    reload(tab: Tab): void { this.commit(tab, "reload"); }

    /** A frame inside a page has got somewhere. */
    frame(tab: Tab, url: string): void {
        this.committed.happens({ tabId: tab.id, frameId: 7, url, transitionType: "auto_subframe", transitionQualifiers: [] });
    }

    close(tab: Tab): void {
        const { windowId, active } = tab;
        this.tabs.splice(this.tabs.indexOf(tab), 1);
        this.closed.push(tab);
        const rest = this.tabs.filter((other) => other.windowId === windowId);
        const [next] = rest;
        if (active && next) this.activate(next);
        if (rest.length === 0) this.windows.splice(this.windows.findIndex(({ id }) => id === windowId), 1);
    }

    /** Command-Shift-T: the tab that was closed last is there again, with its past and another number. */
    reopen(): Tab {
        const last = this.closed.pop();
        if (!last) throw new Error("no tab was closed");
        return this.bringBack(last);
    }

    duplicate(tab: Tab): Tab { return this.bringBack(tab); }

    /** Somebody types into the page, and it will ask before it goes. */
    types(tab: Tab): void { tab.asks = true; }

    /** The answer to that question. If they stay, nobody else ever hears of it. */
    decides(tab: Tab, leaves: boolean): void {
        const { question } = tab;
        if (!question) throw new Error("nobody has asked");
        tab.question = null;
        if (leaves) question.leave();
    }

    /**
     * The browser is closed and started again with the same pages. Every tab gets a new number, and no alarm is left.
     * Unless it is `told`, the pages were back before anybody listened.
     */
    restart(told = true): void {
        this.session.ends();
        this.alarms.clear();
        const before = this.tabs.splice(0);
        this.startup.happens();
        for (const tab of before) {
            const again = { ...tab, id: this.next(), asks: false, question: null, lastAccessed: this.moment() };
            this.tabs.push(again);
            if (told) this.commit(again, "reload");
        }
    }

    tab(id: number | undefined): Tab {
        const found = this.tabs.find((tab) => tab.id === id);
        if (!found) throw new Error(`No tab with id: ${String(id)}.`);
        return found;
    }

    /** What every tab shows. */
    urls(): string[] { return this.tabs.map(urlOf); }
    /** What is in front of the person. */
    get front(): Tab | undefined { return this.tabs.find((tab) => tab.active && tab.windowId === this.focused); }

    // -- what the extension sees ------------------------------------------------------------

    private show(tab: Tab): chrome.tabs.Tab {
        const { id, windowId, incognito, title, active, lastAccessed, going, pinned, muted, group, loading } = tab;
        const index = this.tabs.filter((other) => other.windowId === windowId).indexOf(tab);
        return {
            // A page without a title is shown under its address.
            id, windowId, incognito, title: title || urlOf(tab).replace(/^https?:\/\//, ""), active, lastAccessed, index, url: urlOf(tab),
            ...(going === undefined ? {} : { pendingUrl: going }),
            status: going === undefined && !loading ? "complete" : "loading", mutedInfo: { muted },
            pinned, highlighted: active, selected: active, discarded: false, frozen: false, autoDiscardable: true, groupId: group,
        };
    }

    private next(): number { return this.numbers += 1; }

    /** A moment ago, as Chrome dates tabs: finer than the clock, so that one comes after the other. */
    private moment(): number { return Date.now() - 0.25 + (this.moments += 1) / 2 ** 20; }

    /** This tab is in front in its window. */
    private activate(tab: Tab): void {
        const { active, id: tabId, windowId } = tab;
        for (const other of this.tabs) if (other.windowId === windowId) other.active = other === tab;
        if (!this.blind) tab.lastAccessed = this.moment();
        if (!active) this.activated.happens({ tabId, windowId });
    }

    private turnTo(window: number): void {
        const { away, focused } = this;
        this.away = false;
        this.focused = window;
        if (away || focused !== window) this.focus.happens(window);
    }

    private add(more: Pick<Tab, "windowId" | "pages" | "at" | "ways">, active: boolean): Tab {
        const incognito = this.windows.find(({ id }) => id === more.windowId)?.incognito ?? false;
        const tab: Tab = {
            id: this.next(), incognito, title: "", active: false, lastAccessed: this.moment(), pinned: false, muted: false, group: -1,
            going: undefined, untouched: new Set(), asks: false, question: null, loading: false, ...more,
        };
        this.tabs.push(tab);
        this.created.happens({ ...this.show(tab), active });
        if (active) this.activate(tab);
        return tab;
    }

    /** To the browser a tab that is brought back is one that is loaded once more. */
    private bringBack({ pages, at, ways, windowId, untouched, title }: Tab): Tab {
        const tab = this.add({ windowId, pages: [...pages], at, ways: [...ways] }, true);
        Object.assign(tab, { untouched: new Set(untouched), title });
        this.commit(tab, "reload");
        return tab;
    }

    private goes(tab: Tab, url: string, how: How): void {
        if (this.slow && /^https?:/.test(url)) tab.going = url;
        else this.put(tab, url, how);
    }

    private put(tab: Tab, url: string, how: How): void {
        const there = this.forwards.get(url);
        this.enter(tab, there ?? url, how);
        this.commit(tab, how, ...(there === undefined ? [] : ["server_redirect"]));
    }

    /** A new page in the history of this tab, after the one it shows. */
    private enter(tab: Tab, url: string, how: How): void {
        tab.pages = [...tab.pages.slice(0, tab.at + 1), url];
        tab.ways = [...tab.ways.slice(0, tab.at + 1), how];
        tab.at += 1;
        tab.title = "";
        for (const place of tab.untouched) if (place >= tab.at) tab.untouched.delete(place);
    }

    private commit(tab: Tab, transitionType: How, ...transitionQualifiers: string[]): void {
        tab.loading = this.heavy;
        this.committed.happens({ tabId: tab.id, frameId: 0, url: urlOf(tab), transitionType, transitionQualifiers });
        this.arrived(tab);
        if (!tab.loading) this.completed.happens({ tabId: tab.id, frameId: 0, url: urlOf(tab) });
    }

    /** What is said about a tab that is somewhere now. */
    private arrived(tab: Tab): void {
        const { id } = tab, url = urlOf(tab), isNew = this.addresses.get(id) !== url;
        this.addresses.set(id, url);
        this.updated.happens(id, { status: "loading", ...(isNew ? { url } : {}) }, this.show(tab));
        if (!tab.loading) this.updated.happens(id, { status: "complete" }, this.show(tab));
    }

    private async remove(tab: Tab): Promise<void> {
        // Whoever is told a second time closes it without waiting for the answer.
        if (!tab.asks) { this.close(tab); return; }
        tab.asks = false;
        this.look(tab);
        await new Promise<void>((resolve) => { tab.question = { leave: () => { this.close(tab); resolve(); } }; });
    }

    /** Our pages are gone, and so is the worker. A new one starts from the folder as it is now. */
    private loadAnew(): void {
        this.reloads += 1;
        this.over = true;
        this.session.ends();
        this.alarms.clear();
        for (const tab of this.tabs.filter((one) => urlOf(one).startsWith(OURS))) this.close(tab);
        this.waiting.push(() => { this.installed.happens({ reason: "update" }); });
    }

    /** The same without anybody in between, for the tests themselves. */
    readonly api = {
        storage: { local: this.local, session: this.session, onChanged: this.changed },
        webNavigation: { onCommitted: this.committed, onHistoryStateUpdated: this.renamed, onCompleted: this.completed, onCreatedNavigationTarget: this.led },
        tabs: {
            onCreated: this.created,
            onActivated: this.activated,
            onUpdated: this.updated,
            query: async ({ active, windowId, lastFocusedWindow, currentWindow, url }: chrome.tabs.QueryInfo) => this.tabs
                .filter((tab) => (active === undefined || tab.active === active)
                    && (windowId === undefined || tab.windowId === windowId)
                    && (typeof url !== "string" || fits(urlOf(tab), url))
                    && ((lastFocusedWindow ?? currentWindow) !== true || tab.windowId === this.focused))
                .map((tab) => this.show(tab)),
            get: async (id: number) => this.show(this.tab(id)),
            getCurrent: async () => (this.here ? this.show(this.here) : undefined),
            create: async ({ url = "chrome://newtab/", active = true }: chrome.tabs.CreateProperties) => {
                if (!this.windows.some(({ id }) => id === this.focused)) throw new Error("No current window");
                const made = this.add({ windowId: this.focused, pages: [], at: -1, ways: [] }, active);
                this.opened.push(made.id);
                // It has not got there yet.
                const answer = { ...this.show(made), url: "", pendingUrl: url, status: "loading" };
                this.goes(made, url, "link");
                return answer;
            },
            update: async (...asked: [number, chrome.tabs.UpdateProperties] | [chrome.tabs.UpdateProperties]) => {
                // Without a number it is the tab in front.
                const [tab, { url, active, pinned = false, muted = false }] = asked.length === 1 ? [this.tab(this.front?.id), asked[0]] : [this.tab(asked[0]), asked[1]];
                if (pinned) tab.pinned = true;
                if (muted) tab.muted = true;
                // Bringing a tab forward does not bring its window forward.
                if (active) this.activate(tab);
                if (url !== undefined) {
                    // Nobody has touched the page that is left now, or so Chrome sees it.
                    tab.untouched.add(tab.at);
                    this.goes(tab, url, "link");
                }
                return this.show(tab);
            },
            remove: async (id: number) => this.remove(this.tab(id)),
            goBack: async (id: number) => {
                if (!this.back(this.tab(id))) throw new Error("Cannot find a next page in history.");
            },
        },
        windows: {
            onFocusChanged: this.focus,
            getLastFocused: async () => {
                const last = this.windows.find(({ id }) => id === this.focused) ?? this.windows.at(-1);
                if (!last) throw new Error("No last-focused window");
                return { ...last, type: "normal", focused: !this.away && last.id === this.focused };
            },
            update: async (id: number, { focused }: { readonly focused?: boolean }) => {
                if (!this.windows.some((window) => window.id === id)) throw new Error(`No window with id: ${id}.`);
                if (focused) this.turnTo(id);
            },
        },
        alarms: {
            onAlarm: this.alarm,
            get: async (name: string) => (this.alarms.has(name) ? { name, ...this.alarms.get(name) } : undefined),
            create: async (name: string, { when, delayInMinutes, periodInMinutes }: chrome.alarms.AlarmCreateInfo) => {
                const scheduledTime = when ?? Date.now() + (delayInMinutes ?? periodInMinutes ?? 0) * 60_000;
                this.alarms.set(name, { scheduledTime, ...(periodInMinutes === undefined ? {} : { periodInMinutes }) });
            },
            clear: async (name: string) => this.alarms.delete(name),
        },
        runtime: {
            id: ID as string | undefined,
            onMessage: this.message, onConnect: this.connected, onInstalled: this.installed, onStartup: this.startup,
            getURL: (path: string) => OURS + path,
            getPlatformInfo: async () => ({ os: "mac" }),
            sendMessage: async (message: unknown) => {
                this.told.push(message);
                return this.answers(message);
            },
            connect: ({ name }: { readonly name: string }) => this.line(name, `${OURS}newtab.html`),
            sendNativeMessage: async (name: string, message: { readonly command: string }) => {
                if (!this.host) throw new Error("Specified native messaging host not found.");
                this.asked.push(message.command);
                return this.host(message, name);
            },
            reload: () => { this.loadAnew(); },
        },
        action: {
            setIcon: async ({ path }: { readonly path: Readonly<Record<string, string>> }) => { this.worn.icon = path["16"] ?? ""; this.worn.times += 1; },
            setTitle: async ({ title }: { readonly title: string }) => { this.worn.title = title; },
        },
        commands: { onCommand: this.command },
        extension: { inIncognitoContext: false },
    };

    /** What stands in the place of `chrome`. A script on a site finds no `runtime.id` in it once its extension is gone. */
    readonly seen = this.watched(this.api, "");

    /** The files of the extension, as `fetch` gets them. */
    readonly fetch = this.watch("fetch", async (url: string): Promise<Response> => {
        const { build, files, missing } = this.folder, name = url.replace(OURS, "");
        if (name === "build.json") return new Response(JSON.stringify({ build, files }));
        if (!files.includes(name) || missing.includes(name)) throw new TypeError("Failed to fetch");
        return new Response("");
    });

    private watched<Group extends object>(group: Group, prefix: string): Group {
        return Object.fromEntries(Object.entries(group).map(([name, value]: [string, unknown]) => {
            const path = prefix + name;
            if (typeof value === "function") return [name, IS_ASKED.has(path) ? this.watch(path, value as (...args: unknown[]) => Promise<unknown>) : value];
            const isGroup = typeof value === "object" && value !== null && !(value instanceof Event);
            return [name, isGroup ? this.watched(value, `${path}.`) : value];
        })) as Group;
    }

    private watch<Args extends unknown[], Answer>(name: string, work: (...args: Args) => Promise<Answer>): (...args: Args) => Promise<Answer> {
        return async (...args) => {
            if (this.over) return NEVER;
            this.calls.push(name);
            const answer = await this.around(name, () => work(...args), args) as Answer;
            return this.over ? NEVER : answer;
        };
    }
}

/** The calls that take a moment. Everything else is answered on the spot, or is none. */
const IS_ASKED: ReadonlySet<string> = new Set([
    ...["local", "session"].flatMap((area) => ["get", "set", "remove", "clear", "setAccessLevel"].map((name) => `storage.${area}.${name}`)),
    ...["query", "get", "getCurrent", "create", "update", "remove", "goBack"].map((name) => `tabs.${name}`),
    "windows.update", "windows.getLastFocused", "alarms.get", "alarms.create", "alarms.clear", "action.setIcon", "action.setTitle",
    "runtime.getPlatformInfo", "runtime.sendMessage", "runtime.sendNativeMessage",
]);

function urlOf({ pages, at }: Tab): string {
    return pages[at] ?? "";
}

/** A pattern as Chrome reads it, as far as one is used: it may end in a star. */
function fits(url: string, pattern: string): boolean {
    return pattern.endsWith("*") ? url.startsWith(pattern.slice(0, -1)) : url === pattern;
}
