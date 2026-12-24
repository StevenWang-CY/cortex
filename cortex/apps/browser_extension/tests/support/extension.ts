/**
 * The whole worker, in a browser made of memory and on a line to a Cortex that
 * says what a test wants. It is driven as Chrome drives it: by events alone. The
 * clock stands still until a test lets time pass.
 */
import { vi } from "vitest";
import { answerTo, type Made } from "../../../../../packages/countermand/ts/test/other-side";
import type { Press, Report } from "../../between/messages";
import { DAY, type DayView, type Snapshot, SNAPSHOT, UNKNOWN } from "../../between/snapshot";
import { Chrome, ID, type Tab } from "./chrome";
import { toDo, toUndo, type Wanted } from "./commands";
import { dayNamed } from "./documents";
import { EPOCH, type Said, Socket } from "./socket";

export const KEY = "0123456789abcdef".repeat(4);
export const INSTANCE = "browser_under_test";
export { EPOCH };

/** The time the documents of the contract were written for. */
export const HALF_PAST_THREE = Date.parse("2026-12-22T15:30:00+01:00");

export interface Receipt {
    readonly receipt_id: string;
    readonly authorization_id: string;
    readonly phase: string;
    readonly status: string;
    readonly disposition: string | null;
    readonly error_code: string | null;
    readonly verification_detail: string;
    readonly inverse_payload_json: string;
    readonly attempt: number;
}

export type Command = Awaited<ReturnType<typeof toDo>>;

interface Entry { readonly step: string; readonly phase: string; readonly heard: boolean }

/** Taken before anybody replaces them. The first one really lets others go first. */
const turn = globalThis.setImmediate;
/** These are worked out elsewhere, and nobody knows how long that takes. */
const ELSEWHERE = (["digest", "importKey", "sign", "verify"] as const).map((name) => [name, crypto.subtle[name].bind(crypto.subtle) as (...asked: unknown[]) => Promise<never>] as const);
/** Timers and what is worked out elsewhere take turns, so often in a second, and in a long time at least so often. */
const STEP_MS = 500, STEPS = 200;

export class Extension {
    readonly chrome = Chrome.install();
    /** What was said in the log. */
    readonly log: string[] = [];
    /** What Cortex answers over HTTP. As a rule nobody is there. */
    http: (path: string, init: RequestInit) => Promise<Response> = () => Promise.reject(new TypeError("Failed to fetch"));
    /** What is worked out elsewhere at the moment. */
    private elsewhere = 0;
    /** The build the browser has loaded, whatever lies in the folder by now. */
    private loaded = this.chrome.folder.build;
    /** This browser goes on with what it has loaded, also when it is told to load it anew. */
    stubborn = false;

    constructor(now = HALF_PAST_THREE) {
        vi.useFakeTimers({ now });
        Socket.install();
        const { chrome } = this;
        vi.stubGlobal("fetch", (url: string, init: RequestInit = {}) => (url.startsWith("chrome-extension:") ? chrome.fetch(url) : this.http(url, init)));
        vi.spyOn(console, "warn").mockImplementation((...said: unknown[]) => { this.log.push(said.join(" ")); });
        for (const [name, real] of ELSEWHERE) vi.spyOn(crypto.subtle, name as "digest").mockImplementation(async (...asked) => {
            this.elsewhere += 1;
            try {
                return await real(...asked);
            } finally {
                this.elsewhere -= 1;
            }
        });
        chrome.host = ({ command }) => ({ command, status: command === "get_auth_token" ? "ok" : "error", auth_token: KEY, error: "not in this test" });
        void chrome.local.set({ cortex_client_instance_id_v1: INSTANCE });
        chrome.local.writes.length = 0;
    }

    /** With a window, and with Cortex on the line. */
    static async up(options: Parameters<Extension["meets"]>[0] = {}): Promise<Extension> {
        const extension = new Extension();
        extension.chrome.window();
        await extension.wakes();
        await extension.meets(options);
        return extension;
    }

    // -- the life of a worker -----------------------------------------------------------

    /** Chrome starts the worker, and hands it what has happened meanwhile. */
    async wakes(): Promise<void> {
        const { chrome } = this;
        if (chrome.reloads > 0 && !this.stubborn) this.loaded = chrome.folder.build;
        chrome.over = false;
        vi.stubGlobal("BUILD", this.loaded);
        vi.resetModules();
        await import("../../background");
        for (const deliver of chrome.waiting.splice(0)) deliver();
        await this.settles();
    }

    /** Chrome ends the worker. What it has begun stops where it is. */
    async sleeps(): Promise<void> {
        const { chrome } = this;
        chrome.over = true;
        Socket.cut();
        for (const event of [
            chrome.message, chrome.alarm, chrome.installed, chrome.startup, chrome.command, chrome.committed, chrome.renamed, chrome.completed,
            chrome.led, chrome.created, chrome.activated, chrome.updated, chrome.focus, chrome.connected,
        ]) event.forget();
        for (const line of chrome.lines.splice(0)) line.breaks();
        await this.turns();
        // Its timers go with it. This sets the clock back as well.
        const now = Date.now();
        vi.clearAllTimers();
        vi.setSystemTime(now);
    }

    /** The worker sleeps once, and Cortex is met again. */
    async naps(options: Parameters<Extension["meets"]>[0] = {}): Promise<void> {
        await this.sleeps();
        await this.wakes();
        await this.meets(options);
    }

    /** Everything that has begun is through, but for what waits for the clock. If something has happened to a worker that sleeps, it wakes. */
    async settles(): Promise<void> {
        await this.turns();
        if (this.chrome.waiting.length === 0) return;
        await this.sleeps();
        await this.wakes();
    }

    private async turns(): Promise<void> {
        for (let calm = 0; calm < 5; calm = this.elsewhere > 0 ? 0 : calm + 1) await new Promise((resolve) => { turn(resolve); });
    }

    /** So much time goes by, and alarms ring when they are due. */
    async passes(milliseconds: number): Promise<void> {
        const end = Date.now() + milliseconds, step = Math.max(STEP_MS, milliseconds / STEPS);
        for (;;) {
            await this.settles();
            const now = Date.now();
            if (now >= end) return;
            const due = Math.min(end, ...[...this.chrome.alarms.values()].map(({ scheduledTime }) => Math.max(now, scheduledTime)));
            await vi.advanceTimersByTimeAsync(Math.min(due - now, step));
            this.rings();
        }
    }

    /** So much time goes by while the worker sleeps. An alarm that was due more than once rings once. */
    async sleepsFor(milliseconds: number): Promise<void> {
        await this.sleeps();
        vi.setSystemTime(Date.now() + milliseconds);
        this.rings();
        await this.settles();
    }

    private rings(): void {
        const { alarms, alarm } = this.chrome;
        for (const [name, { scheduledTime, periodInMinutes }] of [...alarms]) {
            if (scheduledTime > Date.now()) continue;
            if (periodInMinutes === undefined) alarms.delete(name);
            else alarms.set(name, { scheduledTime: Date.now() + periodInMinutes * 60_000, periodInMinutes });
            alarm.happens({ name });
        }
    }

    /** The browser is quit and started again with its pages. */
    async restarts(told?: boolean): Promise<void> {
        await this.sleeps();
        this.chrome.restart(told);
        await this.settles();
    }

    // -- Cortex ----------------------------------------------------------------------------

    get line(): Socket { return Socket.latest; }

    /** Cortex picks up, lets the browser in, and says how things stand, as it does whenever somebody comes. */
    async meets({ epoch = EPOCH, day = dayNamed("two Macs"), settings = { execution_mode: "authorized", minimum_consent_revision: 0 } }: {
        readonly epoch?: string; readonly day?: DayView | null; readonly settings?: object | null;
    } = {}): Promise<void> {
        const { line } = this;
        if (line.readyState !== 0) throw new Error("the browser is not calling");
        line.accept();
        await this.settles();
        if (!await this.proves()) throw new Error("it has not proven that it knows the key");
        line.say("AUTH_OK", {}, { boot_id: epoch });
        await this.settles();
        if (settings) line.say("SETTINGS_SYNC", settings);
        if (day) line.say("DAY_VIEW", day);
        await this.settles();
    }

    /**
     * Cortex proves that it knows the key, or somebody else tries to be taken for it. Whether
     * the browser has proven the same after that.
     */
    async proves(made: Made = {}): Promise<boolean> {
        const { line } = this, asked = line.sent.find(({ type }) => type === "AUTH");
        if (!asked) throw new Error("it has not said that it wants to come in");
        const { says, wants } = await answerTo(asked.payload, { key: KEY, at: new URL(line.url).host, ...made });
        await this.says("AUTH_PROOF", says);
        return line.sent.some(({ type, payload }) => type === "AUTH_PROOF" && payload.proof === wants);
    }

    /** The line is lost, or nobody picks up. */
    async hangsUp(code = 1006): Promise<void> {
        this.line.hangUp(code);
        await this.settles();
    }

    async says(type: string, payload: object, more: object = {}): Promise<void> {
        this.line.say(type, payload, more);
        await this.settles();
    }

    /** Everything Cortex was told, over all lines, or only messages of one kind. */
    heard(type?: string): Said[] {
        return Socket.all.flatMap(({ sent }) => sent).filter((said) => type === undefined || said.type === type);
    }

    get receipts(): Receipt[] {
        return this.heard("INTERVENTION_RECEIPT").flatMap(({ payload }) => payload.receipts as Receipt[]);
    }

    /** Ask for a change, and say what was answered to that. */
    async does({ id = "int_1", epoch = EPOCH, ...wanted }: Partial<Wanted>): Promise<readonly [Receipt | undefined, Command]> {
        const command = await toDo({ id, epoch, ...wanted });
        const { length } = this.receipts;
        await this.says("INTERVENTION_APPLY", command);
        return [this.receipts[length], command];
    }

    async undoes(command: Command, how: Parameters<typeof toUndo>[2] = {}): Promise<Receipt | undefined> {
        const { length } = this.receipts;
        await this.says("INTERVENTION_RESTORE", toUndo(command, INSTANCE, how));
        return this.receipts[length];
    }

    /** Cortex has the latest receipt, and tells what became of the whole. */
    async confirms(command: Command, state = "applied"): Promise<void> {
        const latest = this.receipts.at(-1);
        await this.says("INTERVENTION_TRANSACTION_STATE", {
            intervention_id: command.manifest.intervention_id, manifest_sha256: command.manifest.manifest_sha256,
            authorization_id: latest?.authorization_id, state, receipt_results: [{ receipt_id: latest?.receipt_id }],
        });
    }

    // -- the person, and the sites ----------------------------------------------------------

    /** Somebody presses something on one of our pages. What the page is told, or nothing if that takes longer. */
    async press(message: Press, page = "popup.html", tab?: Tab): Promise<boolean | undefined> {
        return this.tells(message, {
            id: ID, url: `chrome-extension://${ID}/${page}`, origin: `chrome-extension://${ID}`, ...(tab ? { tab: { id: tab.id } as chrome.tabs.Tab } : {}),
        });
    }

    /** A script on a site has something to report. */
    async reports(message: Report, tab: Tab): Promise<boolean | undefined> {
        const { id, incognito, pages, at } = tab, url = pages[at] ?? "";
        return this.tells(message, { id: ID, url, origin: new URL(url).origin, tab: { id, incognito, url } as chrome.tabs.Tab });
    }

    private async tells(message: unknown, sender: chrome.runtime.MessageSender): Promise<boolean | undefined> {
        let answer: boolean | undefined;
        this.chrome.message.happens(message, sender, (said) => { answer = said as boolean; });
        await this.settles();
        return answer;
    }

    /** A tab goes somewhere, and that is what it shows then. */
    async goes(tab: Tab, url: string): Promise<string | undefined> {
        this.chrome.go(tab, url);
        await this.settles();
        return tab.pages[tab.at];
    }

    // -- what is kept --------------------------------------------------------------------------

    /** What the pages draw. */
    async shown(): Promise<Snapshot> { return ((await this.chrome.session.get(SNAPSHOT))[SNAPSHOT] as Snapshot | undefined) ?? UNKNOWN; }
    async day(): Promise<DayView | undefined> { return (await this.chrome.local.get(DAY))[DAY] as DayView | undefined; }
    async journal(): Promise<{ readonly entries: readonly Entry[]; readonly damaged: boolean }> { return (await this.chrome.local.get("journal")).journal as never; }
}
