/** Starting Cortex, stopping it, and bringing its window forward, through the whole worker and in real numbers. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { API } from "../../worker/where";
import { Extension, KEY } from "../support/extension";
import { Socket } from "../support/socket";

afterEach(() => { vi.useRealTimers(); });

type Says = Readonly<Record<string, unknown>> | "never";

/** A Mac with Cortex, and with the native host that can start and stop it. */
class Mac {
    readonly extension = new Extension();
    /** What was asked of Cortex and of the native host, in this order. */
    readonly log: string[] = [];
    running = false;
    /** What the native host says. */
    says: Readonly<Record<string, Says>> = {
        launch: { status: "launched" }, stop: { status: "stopped" }, raise_dashboard: { status: "ok" },
    };
    /** Seconds until Cortex is gone after it was asked. */
    endsIn = 2;

    constructor() {
        const { extension } = this, { chrome } = extension;
        chrome.window();
        chrome.host = ({ command }) => {
            if (command === "get_key") return { command, status: "ok", key: KEY };
            this.log.push(command);
            const says = this.says[command];
            return says === "never" ? new Promise(() => undefined) : { command, ...says };
        };
        extension.http = async (url, { method = "GET", headers }) => {
            if (!this.running) throw new TypeError("Failed to fetch");
            const { origin, pathname } = new URL(url);
            this.log.push(`${method} ${pathname}`);
            if (origin !== API) throw new Error(`nothing listens at ${origin}`);
            if (pathname === "/shutdown") {
                expect(headers).toEqual({ "X-Cortex-Auth-Token": KEY });
                setTimeout(() => { this.ends(); }, this.endsIn * 1_000);
            }
            return new Response("{}");
        };
    }

    static async up(): Promise<Mac> {
        const mac = new Mac();
        mac.running = true;
        await mac.extension.wakes();
        await mac.extension.meets();
        return mac;
    }

    static async down(): Promise<Mac> {
        const mac = new Mac();
        await mac.extension.wakes();
        await mac.extension.hangsUp();
        return mac;
    }

    /** Somebody else has taken both ports of Cortex, and knows another key. */
    static async taken(): Promise<Mac> {
        const mac = new Mac();
        mac.running = true;
        await mac.extension.wakes();
        await mac.isTaken();
        return mac;
    }

    /** Whoever calls has reached somebody else, and looks once more whether the key was only an old one. */
    async isTaken(): Promise<void> {
        for (let tries = 0; tries < 2 && this.extension.line.readyState === 0; tries += 1) {
            this.extension.line.accept();
            await this.extension.settles();
            await this.extension.proves({ key: "f".repeat(64) });
        }
    }

    ends(): void {
        this.running = false;
        this.extension.line.hangUp();
    }

    /** Seconds go by. Whoever calls while Cortex is not there finds nobody. */
    async passes(seconds: number): Promise<void> {
        for (let half = 0; half < seconds * 2; half += 1) {
            await this.extension.passes(500);
            if (!this.running && this.extension.line.readyState === 0) await this.extension.hangsUp();
        }
    }

    async shows(): Promise<readonly [string, string | null]> {
        const { link, trouble } = await this.extension.shown();
        return [link, trouble];
    }

    /** What stood in the messages that asked Cortex to end. */
    get said(): readonly object[] { return this.extension.heard("SHUTDOWN").map(({ payload }) => payload); }

    /** Without the many looks whether it still answers. */
    get story(): readonly string[] { return this.log.filter((line) => line !== "GET /health"); }
}

describe("starting", () => {
    it("opens the app, and waits until it is there", async () => {
        const mac = await Mac.down();
        expect(await mac.shows()).toEqual(["down", null]);
        await mac.extension.press({ type: "start" });
        await mac.passes(1);
        expect([await mac.shows(), mac.log]).toEqual([["starting", null], ["launch"]]);
        await mac.passes(20);
        expect(await mac.shows()).toEqual(["starting", null]);
        mac.running = true;
        while (mac.extension.line.readyState !== 0) await mac.passes(0.5);
        await mac.extension.meets();
        expect([await mac.shows(), mac.log]).toEqual([["up", null], ["launch"]]);
    });

    it("does nothing if Cortex is there", async () => {
        const mac = await Mac.up();
        await mac.extension.press({ type: "start" });
        expect([await mac.shows(), mac.log]).toEqual([["up", null], []]);
    });

    it("gives Cortex forty seconds before it says that this did not work", async () => {
        const mac = await Mac.down();
        await mac.extension.press({ type: "start" });
        await mac.passes(39);
        expect(await mac.shows()).toEqual(["starting", null]);
        await mac.passes(4);
        expect(await mac.shows()).toEqual(["down", "start"]);
    });

    it("is not put to sleep by the browser while it waits", async () => {
        const mac = await Mac.down();
        await mac.extension.press({ type: "start" });
        const kept = () => mac.extension.chrome.calls.filter((call) => call === "runtime.getPlatformInfo").length;
        const before = kept();
        // Chrome ends a worker that has called nobody for half a minute.
        await mac.passes(25);
        expect(kept()).toBeGreaterThan(before);
    });

    it("believes that an answer which is late may still come true", async () => {
        const mac = await Mac.down();
        mac.says = { launch: "never" };
        await mac.extension.press({ type: "start" });
        await mac.passes(39);
        mac.running = true;
        while (mac.extension.line.readyState !== 0) await mac.passes(0.5);
        await mac.extension.meets();
        await mac.passes(5);
        expect(await mac.shows()).toEqual(["up", null]);
    });

    it("does not wait for an answer for ever", async () => {
        const mac = await Mac.down();
        mac.says = { launch: "never" };
        await mac.extension.press({ type: "start" });
        await mac.passes(44);
        expect(await mac.shows()).toEqual(["down", "start"]);
    });

    it("says so at once if nobody can start it", async () => {
        const mac = await Mac.down();
        mac.says = { launch: { status: "error", error: "no app" } };
        await mac.extension.press({ type: "start" });
        await mac.passes(4);
        expect(await mac.shows()).toEqual(["down", "start"]);
    });

    it("can be tried again", async () => {
        const mac = await Mac.down();
        mac.says = { launch: { status: "error", error: "no app" } };
        for (let tries = 1; tries <= 2; tries += 1) {
            await mac.extension.press({ type: "start" });
            await mac.passes(4);
            expect([mac.log.length, await mac.shows()]).toEqual([tries, ["down", "start"]]);
        }
    });

    it("looks for it twice a second, and not as often as it can", async () => {
        const mac = await Mac.down();
        await mac.extension.press({ type: "start" });
        await mac.passes(1);
        while (mac.extension.line.readyState !== 0) await mac.extension.passes(500);
        const { line } = mac.extension;
        await mac.extension.hangsUp();
        await mac.extension.passes(400);
        expect(mac.extension.line).toBe(line);
        await mac.extension.passes(100);
        expect(mac.extension.line).not.toBe(line);
    });

    it("has worked as well when Cortex is there but does not let us in", async () => {
        const mac = await Mac.down();
        await mac.extension.press({ type: "start" });
        await mac.passes(1);
        mac.running = true;
        for (let tries = 0; tries < 3; tries += 1) {
            while (mac.extension.line.readyState !== 0) await mac.passes(0.5);
            mac.extension.line.accept();
            await mac.extension.settles();
            await mac.extension.hangsUp(1011);
            if ((await mac.shows())[0] === "refused") break;
        }
        await mac.passes(1);
        expect(await mac.shows()).toEqual(["refused", null]);
    });

    it("opens the app also if somebody else has the place of Cortex: it says itself what is in its way", async () => {
        const mac = await Mac.taken();
        expect(await mac.shows()).toEqual(["down", null]);
        await mac.extension.press({ type: "start" });
        for (let seconds = 0; seconds < 44; seconds += 1) {
            await mac.isTaken();
            await mac.extension.passes(1_000);
        }
        expect([mac.log, await mac.shows()]).toEqual([["launch"], ["down", "start"]]);
    });

    it("has no trouble any more once Cortex is there, however it got there", async () => {
        const mac = await Mac.down();
        mac.says = { launch: { status: "error", error: "no app" } };
        await mac.extension.press({ type: "start" });
        await mac.passes(4);
        await mac.extension.passes(30_000);
        await mac.extension.meets();
        expect(await mac.shows()).toEqual(["up", null]);
        await mac.extension.hangsUp();
        expect(await mac.shows()).toEqual(["down", null]);
    });
});

describe("stopping", () => {
    let mac: Mac;
    beforeEach(async () => { mac = await Mac.up(); });

    it("asks first, waits, and lets the native host look whether it is gone", async () => {
        await mac.extension.press({ type: "stop" });
        expect([await mac.shows(), mac.extension.line.types.at(-1), mac.log]).toEqual([["stopping", null], "SHUTDOWN", []]);
        expect(mac.said).toEqual([{}]);
        // What was said over the line needs a moment to arrive.
        await mac.extension.passes(250);
        expect(mac.log).toEqual([]);
        await mac.extension.passes(150);
        expect(mac.log[0]).toBe("POST /shutdown");
        await mac.passes(5);
        expect([mac.story, await mac.shows()]).toEqual([["POST /shutdown", "stop"], ["down", null]]);
    });

    it("gives Cortex twenty seconds to put things away, and only then the native host helps", async () => {
        mac.endsIn = 1_000;
        await mac.extension.press({ type: "stop" });
        await mac.passes(19.5);
        expect(mac.story).toEqual(["POST /shutdown"]);
        await mac.passes(2);
        expect(mac.story).toEqual(["POST /shutdown", "stop"]);
    });

    it("lets the native host look also if Cortex was gone before it could be asked a second time", async () => {
        await mac.extension.press({ type: "stop" });
        mac.ends();
        await mac.passes(3);
        expect([mac.story, await mac.shows()]).toEqual([["stop"], ["down", null]]);
    });

    it("shows nobody the key who has taken the port of a Cortex that is gone", async () => {
        await mac.extension.press({ type: "stop" });
        // Its line is lost, and somebody still answers over HTTP. They stay for as long as they like.
        await mac.extension.hangsUp();
        await mac.passes(30);
        expect([mac.story, mac.said]).toEqual([["stop"], [{}]]);
    });

    it("needs no key to ask over the line, and goes on without the second way if there is none", async () => {
        await chrome.storage.session.remove("key");
        const { chrome: browser } = mac.extension, { host } = browser;
        browser.host = (question, name) => (question.command === "get_key" ? { command: "error", status: "error", error: "nobody can read it" } : host?.(question, name));
        await mac.extension.press({ type: "stop" });
        await mac.passes(1);
        mac.ends();
        await mac.passes(3);
        expect([mac.said, mac.story, await mac.shows()]).toEqual([[{}], ["stop"], ["down", null]]);
    });

    it("lets the native host do all of it, and at once, if nobody has proven that they are Cortex", async () => {
        const taken = await Mac.taken();
        await taken.extension.press({ type: "stop" });
        await taken.extension.settles();
        expect([taken.log, taken.extension.heard("SHUTDOWN")]).toEqual([["stop"], []]);
        for (const { sent } of Socket.all) expect(JSON.stringify(sent)).not.toContain(KEY);
    });

    it("takes a Cortex that is too busy to answer for one that is there", async () => {
        mac.endsIn = 1_000;
        const { http } = mac.extension;
        mac.extension.http = (url, init) => (url.endsWith("/health") ? Promise.reject(new DOMException("signal timed out", "TimeoutError")) : http(url, init));
        await mac.extension.press({ type: "stop" });
        await mac.passes(19.5);
        expect(mac.story).toEqual(["POST /shutdown"]);
    });

    it.each<[string, Says]>([["it still runs", { status: "error", error: "it is still there" }], ["nothing", "never"], ["something else", { status: "launched" }]])(
        "does not say that Cortex is gone when the native host says %s", async (_, says) => {
            mac.says = { stop: says };
            await mac.extension.press({ type: "stop" });
            await mac.passes(50);
            expect(await mac.shows()).toEqual(["down", "stop"]);
        });

    it("says that it does not know where there is no native host", async () => {
        mac.extension.chrome.host = null;
        await mac.extension.press({ type: "stop" });
        await mac.passes(5);
        expect((await mac.shows())[1]).toBe("stop");
    });

    it("does not look for Cortex as long as it is being stopped", async () => {
        mac.endsIn = 1;
        mac.says = { stop: "never" };
        await mac.extension.press({ type: "stop" });
        const { line } = mac.extension;
        await mac.passes(35);
        await mac.extension.press({ type: "look", build: "first" });
        expect(mac.extension.line).toBe(line);
    });
});

describe("one thing at a time", () => {
    it("a window that comes late does not end what was begun since", async () => {
        const mac = await Mac.up(), { chrome } = mac.extension, { host } = chrome;
        let comes: () => void = () => undefined;
        chrome.host = (message, name) => {
            if (message.command !== "raise_dashboard") return host?.(message, name);
            return new Promise((resolve) => { comes = () => { resolve({ command: "raise_dashboard", status: "ok" }); }; });
        };
        await mac.extension.press({ type: "open" });
        await mac.extension.press({ type: "stop" });
        comes();
        await mac.extension.settles();
        expect(await mac.shows()).toEqual(["stopping", null]);
    });

    it("a start waits for the end of a stop", async () => {
        const mac = await Mac.up();
        await mac.extension.press({ type: "stop" });
        await mac.extension.press({ type: "start" });
        await mac.passes(8);
        expect(mac.story).toEqual(["POST /shutdown", "stop", "launch"]);
    });

    it("two presses of the same button are one", async () => {
        const mac = await Mac.up();
        for (let press = 0; press < 2; press += 1) await mac.extension.press({ type: "stop" });
        await mac.passes(8);
        for (let press = 0; press < 2; press += 1) await mac.extension.press({ type: "start" });
        await mac.passes(2);
        expect(mac.story).toEqual(["POST /shutdown", "stop", "launch"]);
        expect(mac.extension.heard("SHUTDOWN")).toHaveLength(1);
    });
});

describe("opening its window", () => {
    it("brings it forward, from a page and from the keyboard", async () => {
        const mac = await Mac.up();
        await mac.extension.press({ type: "open" });
        mac.extension.chrome.command.happens("open-cortex");
        await mac.extension.settles();
        expect(mac.log).toEqual(["raise_dashboard", "raise_dashboard"]);
        expect(await mac.shows()).toEqual(["up", null]);
    });

    it("asks for it once at a time, however often it is pressed until it is there", async () => {
        const mac = await Mac.up(), { chrome } = mac.extension, answers = chrome.host;
        chrome.host = async (message, name) => {
            const answer = answers?.(message, name);
            await new Promise((resolve) => { setTimeout(resolve, 1_000); });
            return answer;
        };
        for (let press = 0; press < 25; press += 1) await mac.extension.press({ type: "open" });
        await mac.extension.passes(1_000);
        expect(mac.log).toEqual(["raise_dashboard"]);
        await mac.extension.press({ type: "open" });
        expect(mac.log).toEqual(["raise_dashboard", "raise_dashboard"]);
    });

    it("starts Cortex if it is not there, as soon as that is known", async () => {
        const mac = await Mac.down();
        await mac.extension.press({ type: "open" });
        await mac.extension.hangsUp();
        await mac.extension.passes(500);
        expect([await mac.shows(), mac.log]).toEqual([["starting", null], []]);
        await mac.extension.hangsUp();
        expect(mac.log).toEqual(["launch"]);
    });

    it.each([1011, 1002])("brings it forward, and starts nothing, when it is there but does not let us in: %i", async (code) => {
        const mac = new Mac();
        mac.running = true;
        await mac.extension.wakes();
        for (let tries = 0; tries < 2 && mac.extension.line.readyState === 0; tries += 1) {
            mac.extension.line.accept();
            await mac.extension.settles();
            await mac.extension.hangsUp(code);
        }
        const [stands] = await mac.shows();
        expect(["refused", "outdated"]).toContain(stands);
        void mac.extension.press({ type: "open" });
        await mac.extension.settles();
        if (mac.extension.line.readyState === 0) {
            mac.extension.line.accept();
            await mac.extension.settles();
            await mac.extension.hangsUp(code);
        }
        await mac.extension.passes(1_500);
        expect([mac.log, await mac.shows()]).toEqual([["raise_dashboard"], [stands, null]]);
    });

    it("says so if it did not come", async () => {
        const mac = await Mac.up();
        mac.says = { raise_dashboard: { status: "error", error: "no" } };
        await mac.extension.press({ type: "open" });
        expect(await mac.shows()).toEqual(["up", "open"]);
    });
});
