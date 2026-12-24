/** The line to Cortex: how it is opened, held, lost, found again and refused, and that nobody else learns anything on it. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { answerTo, type Made } from "../../../../../packages/countermand/ts/test/other-side";
import { dayNamed } from "../support/documents";
import { EPOCH, Extension, INSTANCE, KEY } from "../support/extension";
import { Socket } from "../support/socket";

afterEach(() => { vi.useRealTimers(); });

const ANOTHER_KEY = "fedcba9876543210".repeat(4);
/** Where the build for tests looks for Cortex. */
const AT = "127.0.0.1:19473";
const link = async (extension: Extension) => (await extension.shown()).link;
/** How often the native host was asked for the key. */
const asked = ({ chrome }: Extension) => chrome.asked.filter((command) => command === "get_auth_token").length;

async function awake(): Promise<Extension> {
    const extension = new Extension();
    await extension.wakes();
    return extension;
}

/** Cortex picks up, and this is its key. Whether the browser has the same, and is let in. */
async function picksUp(extension: Extension, key: string): Promise<boolean> {
    const { line } = extension;
    if (line.readyState !== 0) return false;
    line.accept();
    await extension.settles();
    if (!await extension.proves({ key })) return false;
    await extension.says("AUTH_OK", {}, { boot_id: EPOCH });
    await extension.says("DAY_VIEW", dayNamed("two Macs"));
    return true;
}

/** Somebody picks up, and closes the door as soon as the browser wants to come in. */
async function closes(extension: Extension, code = 1011): Promise<void> {
    const { line } = extension;
    if (line.readyState !== 0) return;
    line.accept();
    await extension.settles();
    await extension.hangsUp(code);
}

describe("the greeting", () => {
    it("lets Cortex prove that it knows the key, then does the same, and only then says who it is", async () => {
        const extension = await awake(), { line } = extension;
        line.accept();
        await extension.settles();
        expect(line.sent).toMatchObject([{ type: "AUTH", payload: { nonce: expect.stringMatching(/^[0-9a-f]{64}$/) as string, supported_protocol_versions: ["3.0"] } }]);
        expect(await extension.proves()).toBe(true);
        expect(line.types).toEqual(["AUTH", "AUTH_PROOF"]);
        await extension.says("AUTH_OK", {});
        expect(line.sent[2]).toMatchObject({ type: "IDENTIFY", payload: { client_type: "chrome", client_instance_id: INSTANCE } });
        expect(JSON.stringify(line.sent)).not.toContain(KEY);
    });

    it("says nothing, and hears nothing, before it is over", async () => {
        const extension = await awake();
        extension.line.accept();
        await extension.says("DAY_VIEW", dayNamed("two Macs"));
        void extension.press({ type: "goal", title: "write" });
        await extension.settles();
        expect([extension.line.types, await extension.day()]).toEqual([["AUTH"], undefined]);
        await extension.proves();
        await extension.says("DAY_VIEW", dayNamed("two Macs"));
        expect([extension.line.types, await extension.day()]).toEqual([["AUTH", "AUTH_PROOF"], undefined]);
    });

    it("comes before everything else, also before what a page has to report", async () => {
        const extension = await awake();
        const talk = extension.chrome.window("https://www.youtube.com/watch?v=1");
        extension.line.accept();
        await extension.settles();
        await extension.reports({
            type: "reading",
            reading: { site: "youtube", what: "video", title: "A talk", url: "https://www.youtube.com/watch?v=1", place: { kind: "video", at: 1, of: 100 }, seconds: 30, since: 1 },
        }, talk);
        expect(extension.line.types).toEqual(["AUTH"]);
    });

    it("happens once on each line, also if the key comes when there is another line already", async () => {
        const extension = await awake();
        let give: (key: string) => void = () => undefined;
        extension.chrome.host = async ({ command }) => ({ command, status: "ok", auth_token: await new Promise<string>((resolve) => { give = resolve; }) });
        extension.line.accept();
        await extension.settles();
        await extension.hangsUp();
        await extension.press({ type: "look", build: "first" });
        extension.line.accept();
        await extension.settles();
        give(KEY);
        await extension.settles();
        expect(Socket.all.map(({ types }) => types)).toEqual([[], ["AUTH"]]);
    });

    it("ends without a key, and says why", async () => {
        const nobody = await awake();
        nobody.chrome.host = null;
        nobody.line.accept();
        await nobody.settles();
        expect([await link(nobody), nobody.line.readyState]).toEqual(["unlinked", 3]);
        const broken = await awake();
        broken.chrome.host = ({ command }) => ({ command, status: "error", error: "no such file" });
        broken.line.accept();
        await broken.settles();
        expect([await link(broken), broken.line.readyState]).toEqual(["refused", 3]);
    });

    it("misses nothing that is said while the door opens", async () => {
        const extension = await awake(), { line } = extension;
        line.accept();
        await extension.settles();
        await extension.proves();
        line.say("AUTH_OK");
        line.say("DAY_VIEW", dayNamed("two Macs"));
        await extension.settles();
        expect(await extension.day()).toBeDefined();
        expect(line.types.slice(0, 3)).toEqual(["AUTH", "AUTH_PROOF", "IDENTIFY"]);
    });

    it("happens once, however often the door is opened", async () => {
        const extension = await awake();
        await extension.meets();
        await extension.says("AUTH_OK", {});
        expect(extension.line.types.filter((type) => type === "IDENTIFY")).toHaveLength(1);
    });

    it("is not waited for forever, whether nobody picks up or nobody answers", async () => {
        const extension = await awake(), { line } = extension;
        await extension.passes(39_000);
        expect(line.readyState).toBe(0);
        await extension.passes(1_000);
        expect([line.readyState, await link(extension)]).toEqual([3, "down"]);
        for (const proven of [false, true]) {
            await extension.passes(30_000);
            const { line: next } = extension;
            next.accept();
            await extension.settles();
            if (proven) await extension.proves();
            await extension.passes(41_000);
            expect([next === line, next.readyState, await link(extension)]).toEqual([false, 3, "down"]);
        }
    });

    it("survives a key that takes longer than Cortex waits for it", async () => {
        const extension = await awake();
        extension.chrome.host = async ({ command }) => {
            await new Promise((resolve) => { setTimeout(resolve, 12_000); });
            return { command, status: "ok", auth_token: KEY };
        };
        extension.line.accept();
        await extension.passes(10_000);
        await extension.hangsUp(1008);
        await extension.passes(2_500);
        await extension.meets();
        expect([await link(extension), Socket.all.length, asked(extension)]).toEqual(["up", 2, 1]);
    });
});

describe("somebody else in the place of Cortex", () => {
    /** They say whatever Cortex could say once it has let somebody in. */
    async function goesOn(extension: Extension): Promise<void> {
        await extension.says("AUTH_OK", {});
        await extension.says("SETTINGS_SYNC", { execution_mode: "authorized", minimum_consent_revision: 0 });
        await extension.says("DAY_VIEW", dayNamed("two Macs"));
        await extension.does({ target: "https://docs.parser.test/split" });
        await extension.says("CONTEXT_REQUEST", {}, { correlation_id: "question-1" });
    }

    it.each<readonly [string, Made | null]>([
        ["says at once that all is well", null],
        ["proves to know another key", { key: ANOTHER_KEY }],
        ["sends back our own proof", { side: "client" }],
        ["hands on what a Cortex at another port says", { at: "127.0.0.1:9473" }],
        ["hands on what Cortex says, and has kept us waiting until it began", { listening_ms: 0 }],
        ["speaks an older version", { version: "2.0" }],
    ])("hears a number and what we speak, and nothing else: somebody who %s", async (_, made) => {
        const extension = await awake();
        extension.chrome.window("https://www.youtube.com/watch?v=a-page-that-is-nobodys-business");
        for (let time = 0; time < 4; time += 1) {
            while (extension.line.readyState !== 0) await extension.passes(30_000);
            extension.line.accept();
            await extension.passes(100);
            if (made) await extension.proves(made);
            void extension.press({ type: "goal", title: "a goal that is nobody's business" });
            await goesOn(extension);
            if (!made) await extension.hangsUp();
        }
        expect(Socket.all.length).toBeGreaterThanOrEqual(4);
        for (const { sent } of Socket.all) {
            expect(sent.map(({ type, payload }) => [type, Object.keys(payload)])).toEqual([["AUTH", ["nonce", "supported_protocol_versions"]]]);
        }
        const heard = JSON.stringify(Socket.all.map(({ sent }) => sent));
        for (const secret of [KEY, INSTANCE, "nobodys-business", "nobody's business"]) expect(heard).not.toContain(secret);
        // What the person reads is what they read when Cortex does not run, and nothing was done.
        expect([await link(extension), await extension.day(), extension.receipts, extension.chrome.tabs.length]).toEqual(["down", undefined, [], 1]);
    });

    it.each([[1_000, "down"], [6_000, "up"]] as const)("has to have been there when we called, and not only when they picked up: there for %i ms after five seconds, %s", async (listening_ms, reads) => {
        const extension = await awake();
        for (let time = 0; time < 2 && extension.line.readyState === 0; time += 1) {
            await extension.passes(5_000);
            extension.line.accept();
            await extension.settles();
            if (await extension.proves({ listening_ms })) await extension.says("AUTH_OK", {});
        }
        await extension.says("DAY_VIEW", dayNamed("two Macs"));
        expect(await link(extension)).toBe(reads);
    });

    it("has one chance on a line, and none before they were asked", async () => {
        const slow = await awake(), { line: first } = slow;
        slow.chrome.host = () => new Promise(() => undefined);
        first.accept();
        await slow.says("AUTH_PROOF", {});
        expect([first.types, first.readyState]).toEqual([[], 3]);
        const extension = await awake(), { line } = extension;
        line.accept();
        await extension.settles();
        const [asked] = line.sent;
        line.say("AUTH_PROOF", (await answerTo(asked?.payload ?? {}, { key: ANOTHER_KEY, at: AT })).says);
        line.say("AUTH_PROOF", (await answerTo(asked?.payload ?? {}, { key: KEY, at: AT })).says);
        await extension.settles();
        expect([line.types, line.readyState]).toEqual([["AUTH"], 3]);
    });

    it("makes no difference to the real one, as soon as that is there", async () => {
        const extension = await awake();
        await picksUp(extension, ANOTHER_KEY);
        await picksUp(extension, ANOTHER_KEY);
        expect(await link(extension)).toBe("down");
        while (extension.line.readyState !== 0) await extension.passes(1_000);
        expect(await picksUp(extension, KEY)).toBe(true);
        expect(await link(extension)).toBe("up");
    });
});

describe("while the line is open", () => {
    it("everything that is said has a number, whoever says it, and the next line goes on counting", async () => {
        const extension = await Extension.up();
        await extension.press({ type: "pause", act: { kind: "pause" } });
        await extension.says("CONTEXT_REQUEST", {}, { correlation_id: "question-1" });
        expect(extension.line.types).toEqual(["AUTH", "AUTH_PROOF", "IDENTIFY", "ACTIVITY_SYNC", "IN_FRONT", "PAUSE_ACT", "CONTEXT_RESPONSE"]);
        expect(extension.line.sent.at(-1)).toMatchObject({ type: "CONTEXT_RESPONSE", correlation_id: "question-1", protocol_version: "3.0" });
        await extension.hangsUp();
        await extension.passes(500);
        await extension.meets();
        const numbers = extension.heard().map(({ sequence }) => sequence);
        expect(numbers.length).toBeGreaterThan(6);
        expect(numbers).toEqual(numbers.map((_, index) => index + 1));
    });

    it("what nobody can read does no harm", async () => {
        const extension = await Extension.up(), { line } = extension;
        for (const data of ["{ unreadable", '{"type":"DAY_VIEW","payload":[]}', '{"payload":{}}', "null", ""]) line.onmessage?.({ data });
        await extension.says("DAY_VIEW", { ...dayNamed("no goal"), rev: 1e6 });
        expect(await extension.day()).toMatchObject({ rev: 1e6 });
    });

    it("the worker is kept awake, and no longer than that", async () => {
        const extension = await Extension.up();
        const kept = () => extension.chrome.calls.filter((call) => call === "runtime.getPlatformInfo").length;
        await extension.passes(61_000);
        expect(kept()).toBe(3);
        await extension.hangsUp();
        for (let tries = 0; tries < 20; tries += 1) {
            await extension.passes(30_000);
            if (extension.line.readyState === 0) await extension.hangsUp();
        }
        expect(kept()).toBe(3);
        expect(vi.getTimerCount()).toBe(0);
    });

    it("there is one line, however often somebody wants one", async () => {
        const extension = await Extension.up();
        await extension.press({ type: "look", build: "first" });
        extension.chrome.alarm.happens({ name: "reach" });
        await extension.press({ type: "goal", title: "write" });
        expect(Socket.all).toHaveLength(1);
    });
});

describe("when the line is lost", () => {
    it("it is opened again soon, then less and less often, and then twice a minute", async () => {
        const extension = await Extension.up();
        const gaps: number[] = [];
        for (let tries = 1; tries <= 8; tries += 1) {
            const since = Date.now();
            await extension.hangsUp();
            while (Socket.all.length === tries) await extension.passes(500);
            gaps.push((Date.now() - since) / 1_000);
        }
        // The first look of every half minute comes in between.
        expect(gaps).toEqual([0.5, 1, 2, 4, 8, 14.5, 30, 30]);
    });

    it("it is looked for by one at a time, also if somebody looks in between", async () => {
        const extension = await Extension.up();
        await extension.hangsUp();
        await extension.passes(300);
        await extension.press({ type: "look", build: "first" });
        expect(Socket.all).toHaveLength(2);
        await extension.hangsUp();
        await extension.passes(900);
        expect(Socket.all).toHaveLength(2);
        await extension.passes(100);
        expect(Socket.all).toHaveLength(3);
    });

    it("that is said at once, and presses are not kept for later", async () => {
        const extension = await Extension.up();
        await extension.hangsUp();
        expect(await link(extension)).toBe("down");
        expect(await extension.press({ type: "goal", title: "write" })).toBeUndefined();
        await extension.hangsUp();
        await extension.passes(30_000);
        await extension.meets();
        expect(extension.heard("GOAL_SET")).toEqual([]);
    });

    it("it is no refusal, whatever the code says", async () => {
        const extension = await Extension.up();
        // Cortex hangs up on a client that is too slow with the very same code.
        await extension.hangsUp(1011);
        await extension.passes(500);
        await extension.meets();
        expect([await link(extension), asked(extension)]).toEqual(["up", 1]);
    });

    it("nobody listens to it any more", async () => {
        const extension = await Extension.up(), { line: old } = extension;
        const { onmessage } = old;
        await extension.hangsUp();
        await extension.passes(500);
        await extension.meets();
        onmessage?.({ data: JSON.stringify({ type: "DAY_VIEW", payload: { ...dayNamed("no goal"), rev: 1e9 } }) });
        await extension.settles();
        expect(await extension.day()).not.toMatchObject({ rev: 1e9 });
    });

    it("a press waits a moment for the next one", async () => {
        const extension = await Extension.up();
        await extension.hangsUp();
        let answer: unknown;
        void extension.press({ type: "goal", title: "write" }).then((said) => { answer = said; });
        await extension.settles();
        await extension.meets();
        expect([answer, extension.heard("GOAL_SET")]).toMatchObject([undefined, [{ payload: { title: "write" } }]]);
    });
});

describe("a door that stays closed", () => {
    /** Whoever is there has another key than ours, or closes the door in our face. What the person reads then, and how that goes. */
    const WAYS = [
        ["whoever is there has another key", "down", (extension: Extension) => picksUp(extension, ANOTHER_KEY)],
        ["whoever is there sends us away", "refused", (extension: Extension) => closes(extension)],
    ] as const;

    it("is tried at once with a new key if ours is an old one, and nobody hears of it", async () => {
        const extension = await awake();
        extension.chrome.host = ({ command }) => ({ command, status: "ok", auth_token: asked(extension) > 1 ? ANOTHER_KEY : KEY });
        expect(await picksUp(extension, ANOTHER_KEY)).toBe(false);
        expect(await link(extension)).toBe("unknown");
        expect(await picksUp(extension, ANOTHER_KEY)).toBe(true);
        expect([await link(extension), asked(extension)]).toEqual(["up", 2]);
    });

    it.each([[1008, false], [1008, true], [1011, false], [1011, true]])("is tried at once with a new key after code %i, also after we have proven ours: %s", async (code, proven) => {
        const extension = await awake();
        extension.chrome.host = ({ command }) => ({ command, status: "ok", auth_token: asked(extension) > 1 ? ANOTHER_KEY : KEY });
        extension.line.accept();
        await extension.settles();
        // Another key was made while we were at it.
        if (proven) expect(await extension.proves()).toBe(true);
        await extension.hangsUp(code);
        expect(await link(extension)).toBe("unknown");
        expect(await picksUp(extension, ANOTHER_KEY)).toBe(true);
        expect([await link(extension), asked(extension)]).toEqual(["up", 2]);
    });

    it("finds its way back when another key is made while the line is open", async () => {
        const extension = await Extension.up();
        extension.chrome.host = ({ command }) => ({ command, status: "ok", auth_token: ANOTHER_KEY });
        await extension.hangsUp(1011);
        await extension.passes(500);
        expect(await picksUp(extension, ANOTHER_KEY)).toBe(false);
        expect(await picksUp(extension, ANOTHER_KEY)).toBe(true);
        expect([await link(extension), asked(extension)]).toEqual(["up", 2]);
    });

    it("does not swallow the press for which it was tried", async () => {
        const extension = await awake();
        extension.chrome.host = ({ command }) => ({ command, status: "ok", auth_token: asked(extension) > 1 ? ANOTHER_KEY : KEY });
        await extension.hangsUp();
        void extension.press({ type: "goal", title: "write" });
        await extension.settles();
        expect([await picksUp(extension, ANOTHER_KEY), await picksUp(extension, ANOTHER_KEY)]).toEqual([false, true]);
        expect(extension.heard("GOAL_SET")).toMatchObject([{ payload: { title: "write" } }]);
    });

    it("does not start a program with every look if that has no key to give", async () => {
        const extension = await awake();
        extension.chrome.host = ({ command }) => ({ command, status: "error", error: "no such file" });
        const looks = async (seconds: number) => {
            for (let second = 0; second < seconds; second += 1) {
                await extension.press({ type: "look", build: "first" }, "setup.html");
                if (extension.line.readyState === 0) extension.line.accept();
                await extension.passes(1_000);
            }
            return asked(extension);
        };
        expect(await looks(5)).toBe(1);
        expect(await looks(5)).toBe(2);
    });

    it.each(WAYS)("is tried at once again when nobody was there in the meantime, for Cortex may have changed its mind: %s", async (_, __, stays) => {
        const extension = await awake();
        for (let half = 0; half < 40; half += 1) {
            await stays(extension);
            await extension.passes(30_000);
        }
        // By now minutes go by between two attempts. Then Cortex ends, and comes back.
        while (extension.line.readyState !== 0) await extension.passes(30_000);
        await extension.hangsUp();
        await extension.passes(30_000);
        await stays(extension);
        extension.chrome.host = ({ command }) => ({ command, status: "ok", auth_token: ANOTHER_KEY });
        expect(await picksUp(extension, ANOTHER_KEY)).toBe(true);
    });

    it.each(WAYS)("is tried again and again with a new key, and opens as soon as that fits: %s", async (_, reads, stays) => {
        const extension = await awake();
        await stays(extension);
        await stays(extension);
        expect(await link(extension)).toBe(reads);
        for (let minute = 0; minute < 60; minute += 1) {
            await extension.passes(30_000);
            await stays(extension);
        }
        // Every key starts a program on this Mac, so nobody asks for one twice a minute, for half an hour.
        expect(asked(extension)).toBeGreaterThan(8);
        expect(asked(extension)).toBeLessThan(16);
        // Then the browser is connected anew in the app.
        extension.chrome.host = ({ command }) => ({ command, status: "ok", auth_token: ANOTHER_KEY });
        for (let half = 0; half < 11 && await link(extension) !== "up"; half += 1) {
            await extension.passes(30_000);
            await picksUp(extension, ANOTHER_KEY);
        }
        expect(await link(extension)).toBe("up");
    });

    it.each(WAYS)("is tried every few seconds while somebody looks on: %s", async (_, __, stays) => {
        const extension = await awake();
        await stays(extension);
        await stays(extension);
        const before = asked(extension);
        const looks = async (seconds: number, then: (extension: Extension) => Promise<unknown>) => {
            for (let second = 0; second < seconds; second += 3) {
                await extension.passes(3_000);
                await extension.press({ type: "look", build: "first" }, "setup.html");
                await then(extension);
            }
        };
        await looks(60, stays);
        expect(asked(extension) - before).toBeGreaterThanOrEqual(9);
        expect(asked(extension) - before).toBeLessThanOrEqual(12);
        extension.chrome.host = ({ command }) => ({ command, status: "ok", auth_token: ANOTHER_KEY });
        await looks(6, () => picksUp(extension, ANOTHER_KEY));
        expect(await link(extension)).toBe("up");
    });

    it.each(WAYS)("stands as it stood while it is tried again: %s", async (_, reads, stays) => {
        const extension = await awake();
        await stays(extension);
        await stays(extension);
        await extension.passes(30_000);
        extension.line.accept();
        await extension.settles();
        expect(await link(extension)).toBe(reads);
    });

    it("is another matter if the two speak different versions: that is no matter of the key", async () => {
        const extension = await awake();
        await closes(extension, 1002);
        expect([await link(extension), Socket.all.length]).toEqual(["outdated", 1]);
        await extension.passes(30_000);
        await extension.meets();
        expect([await link(extension), asked(extension)]).toEqual(["up", 1]);
        // The same when Cortex is replaced while it runs. Nobody becomes younger by being asked again.
        await extension.hangsUp();
        await extension.passes(500);
        await closes(extension, 1002);
        const { length } = Socket.all;
        await extension.passes(10_000);
        expect([await link(extension), Socket.all.length - length]).toEqual(["outdated", 0]);
    });

    it("is not there at all if nobody picks up, and then the native host is asked once, however long that lasts", async () => {
        const extension = await awake();
        await extension.hangsUp();
        for (let minute = 0; minute < 40; minute += 1) {
            await extension.passes(30_000);
            await extension.hangsUp();
        }
        expect([await link(extension), asked(extension)]).toEqual(["down", 1]);
    });

    it("does not open for somebody the app has never met, and whoever waits is told so", async () => {
        const extension = await awake();
        extension.chrome.host = null;
        await extension.hangsUp();
        expect(await link(extension)).toBe("unlinked");
        expect(await extension.press({ type: "goal", title: "write" })).toBeUndefined();
        await extension.hangsUp();
        expect(extension.heard("GOAL_SET")).toEqual([]);
    });
});
