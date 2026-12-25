import { once } from "node:events";
import { mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { type AddressInfo, connect, createServer, type Server, type Socket } from "node:net";
import { networkInterfaces, tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { WebSocket } from "ws";
import type { Frame } from "@shared/wire/envelope";
import { isHere } from "../src/connection/address";
import { Connection, LARGEST, type Link, type Pace, USUAL_PACE } from "../src/connection/connection";
import { readKey } from "../src/connection/key";
import { Door, KEY, type Said } from "./door";
import { soon } from "./soon";

const SELF = { client_type: "vscode", client_instance_id: "vscode_window_1", program: "Cursor" } as const;
/** Not every machine has the second address of its own. */
const SIX = Object.values(networkInterfaces()).flat().some((one) => one?.address === "::1");
/** Tries often. Everything else takes longer than a test, unless it is what the test is about. */
const QUICK: Pace = { first: 20, longest: 80, hurry: 400, greeting: 60_000, beat: 60_000 };

let door: Door;
let connection: Connection;
let links: Link[];
let met: string[];
let heard: Frame[];
/** Whether something could be said at the moment the line went down. */
let couldSay: boolean[];

function line(key: string | null = KEY, pace = QUICK): Connection {
    return new Connection({
        self: SELF,
        boot: "boot-1",
        key: () => key,
        turned: (link) => {
            links.push(link);
            if (link === "down") couldSay.push(connection.say("PAUSE_ACT", {}));
        },
        met: (epoch) => met.push(epoch),
        heard: (frame) => heard.push(frame),
    }, pace);
}

beforeEach(async () => {
    door = await Door.open();
    [links, met, heard, couldSay] = [[], [], [], []];
    connection = line();
});

afterEach(async () => {
    connection.close();
    await door.close();
});

describe("the greeting", () => {
    it("lets Cortex prove that it knows the key, does the same, then says who this is, then counts as up", async () => {
        connection.open(door.address);
        expect(connection.say("PAUSE_ACT", { kind: "pause" })).toBe(false);
        await soon(() => expect(links).toEqual(["up"]));
        await soon(() => expect(door.types).toEqual(["AUTH", "AUTH_PROOF", "IDENTIFY"]));
        expect(door.said[0]?.payload).toEqual({ nonce: expect.stringMatching(/^[0-9a-f]{64}$/) as string, supported_protocol_versions: ["3.0"] });
        expect(door.said[2]?.payload).toEqual(SELF);
        expect(JSON.stringify(door.said)).not.toContain(KEY);
        expect(met).toEqual(["epoch-1"]);
    });

    it("comes before anything that is said on meeting", async () => {
        connection = new Connection({
            self: SELF, boot: "boot-1", key: () => KEY, turned: () => undefined, heard: () => undefined,
            met: () => connection.say("INTERVENTION_RECEIPT", {}),
        }, QUICK);
        connection.open(door.address);
        await soon(() => expect(door.types).toEqual(["AUTH", "AUTH_PROOF", "IDENTIFY", "INTERVENTION_RECEIPT"]));
    });

    it("happens once, however often Cortex says welcome", async () => {
        connection.open(door.address);
        await soon(() => expect(links).toEqual(["up"]));
        door.send(door.guests[0], "AUTH_OK", {});
        door.send(door.guests[0], "DAY_VIEW", {});
        await soon(() => expect(heard.at(-1)?.type).toBe("DAY_VIEW"));
        expect([links, met]).toEqual([["up"], ["epoch-1"]]);
    });

    it("can be said once more, to hear anew how everything stands", async () => {
        connection.again();
        connection.open(door.address);
        await soon(() => expect(links).toEqual(["up"]));
        connection.again();
        await soon(() => expect(door.types).toEqual(["AUTH", "AUTH_PROOF", "IDENTIFY", "IDENTIFY"]));
        expect(door.said[3]?.payload).toEqual(SELF);
        // Nothing was lost meanwhile, so nobody has to be told that they met.
        expect(met).toEqual(["epoch-1"]);
    });

    it("is over before anything else is said or heard", async () => {
        const waiting: WebSocket[] = [];
        door.welcome = (guest) => waiting.push(guest);
        connection.open(door.address);
        await soon(() => expect(waiting).toHaveLength(1));
        expect(connection.say("PAUSE_ACT", { kind: "pause" })).toBe(false);
        door.send(waiting[0], "DAY_VIEW", {});
        door.send(waiting[0], "AUTH_OK", {});
        await soon(() => expect(door.types).toEqual(["AUTH", "AUTH_PROOF", "IDENTIFY"]));
        expect(heard).toEqual([]);
    });

    it("gives no key to anybody if there is none", async () => {
        connection = line(null);
        connection.open(door.address);
        await soon(() => expect(door.guests.length).toBeGreaterThan(1));
        expect(door.said).toEqual([]);
        expect(links).toEqual(["down"]);
    });

    it.each(["meet", "welcome"] as const)("is given up when nobody answers, and tried again: %s", async (which) => {
        door[which] = () => undefined;
        connection = line(KEY, { ...QUICK, greeting: 100 });
        connection.open(door.address);
        await soon(() => expect(door.guests.length).toBeGreaterThan(1));
        expect(links).toEqual(["down"]);
    });

    it("is given up as well if whoever listens there does not speak at all", async () => {
        const callers: Socket[] = [];
        const silent = createServer((caller) => callers.push(caller.on("error", () => undefined))).listen(0, "127.0.0.1");
        await once(silent, "listening");
        connection = line(KEY, { ...QUICK, greeting: 100 });
        connection.open(`ws://127.0.0.1:${(silent.address() as AddressInfo).port}`);
        await soon(() => expect(callers.length).toBeGreaterThan(1));
        expect(links).toEqual(["down"]);
        connection.close();
        for (const caller of callers) caller.destroy();
        silent.close();
    });

    it("may take only so long, but what comes after it may last", async () => {
        connection = line(KEY, { ...QUICK, greeting: 150 });
        const { welcome } = door;
        // The first try ends before its time is over.
        door.welcome = (guest) => (door.guests.length === 1 ? guest.close(1001) : welcome(guest));
        connection.open(door.address);
        await soon(() => expect(links).toEqual(["down", "up"]));
        await new Promise((resolve) => { setTimeout(resolve, 400); });
        expect([links, door.guests.length]).toEqual([["down", "up"], 2]);
    });

    it.each([
        ["refused", 1011, "invalid auth token"],
        ["refused", 1008, "auth timeout"],
        ["outdated", 1002, "unsupported protocol"],
    ] as const)("knows when it is %s (%i), at whichever word, and does not give up", async (link, code, reason) => {
        const { meet, welcome } = door;
        for (const which of ["meet", "welcome"] as const) {
            links.length = 0;
            door[which] = (guest: WebSocket) => guest.close(code, reason);
            connection.open(door.address);
            await soon(() => expect(links.at(-1)).toBe(link));
            Object.assign(door, { meet, welcome });
            await soon(() => expect(links.slice(-2)).toEqual([link, "up"]));
        }
    });
});

describe("somebody else in the place of Cortex", () => {
    const COMMAND = { type: "INTERVENTION_APPLY", payload: { intervention_id: "int_1" } };

    it.each<readonly [string, Partial<Pick<Door, "made" | "meet">>]>([
        ["says at once that all is well", { meet: (guest) => guest.send(JSON.stringify({ type: "AUTH_OK", payload: {} })) }],
        ["proves to know another key", { made: { key: "f".repeat(64) } }],
        ["sends back our own proof", { made: { side: "client" } }],
        ["hands on what a Cortex at another port says", { made: { at: "127.0.0.1:9473" } }],
        ["hands on what one at another address says", { made: { at: "[::1]:9473" } }],
        ["speaks an older version", { made: { version: "2.0" } }],
        ["sends nonsense", { meet: (guest) => guest.send('{"type": "AUTH_PROOF", "payload": {"proof": "0", "nonce": 7}}') }],
    ])("hears a number and what we speak, and nothing else: somebody who %s", async (_, how) => {
        const { welcome } = door;
        Object.assign(door, how, { welcome: (guest: WebSocket) => { welcome(guest); guest.send(JSON.stringify(COMMAND)); } });
        connection = line(KEY, { ...QUICK, greeting: 200 });
        connection.open(door.address);
        await soon(() => {
            for (const guest of door.guests) if (guest.readyState === guest.OPEN) guest.send(JSON.stringify(COMMAND));
            expect(door.guests.length).toBeGreaterThan(3);
        });
        expect(connection.say("PAUSE_ACT", {})).toBe(false);
        connection.close();
        expect(door.said.map(({ type, payload }) => [type, Object.keys(payload)])).toEqual(door.said.map(() => ["AUTH", ["nonce", "supported_protocol_versions"]]));
        expect(new Set(door.said.map(({ payload }) => payload.nonce)).size).toBe(door.said.length);
        expect(JSON.stringify(door.said)).not.toMatch(new RegExp(`${KEY}|${SELF.client_instance_id}`));
        // It is as if Cortex did not run.
        expect([links, met, heard]).toEqual([["down"], [], []]);
    });

    /** They pick up, and what we say goes on to the real one, and back. */
    async function between(port = 0): Promise<{ readonly server: Server; readonly callers: Socket[]; readonly heard: Buffer[]; hand(caller: Socket, on: number): void }> {
        const callers: Socket[] = [], said: Buffer[] = [];
        const server = createServer((caller) => callers.push(caller.on("error", () => undefined).on("data", (data) => said.push(data)).pause())).listen(port, "127.0.0.1");
        await once(server, "listening");
        return {
            server, callers, heard: said,
            hand(caller, on) {
                const there = connect(on, "127.0.0.1").on("error", () => undefined);
                caller.pipe(there).pipe(caller);
            },
        };
    }

    it("gets nowhere by handing on every word to a Cortex at another port", async () => {
        const middle = await between();
        middle.server.on("connection", (caller) => middle.hand(caller, door.port));
        connection.open(`ws://127.0.0.1:${(middle.server.address() as AddressInfo).port}`);
        await soon(() => expect(door.guests.length).toBeGreaterThan(1));
        connection.close();
        expect([links, door.types.every((type) => type === "AUTH")]).toEqual([["down"], true]);
        expect(Buffer.concat(middle.heard).toString()).not.toContain(KEY);
        middle.server.close();
    });

    it("gets nowhere by letting go of the port and not of us", async () => {
        const middle = await between(), { port } = middle.server.address() as AddressInfo;
        connection.open(`ws://127.0.0.1:${port}`);
        await soon(() => expect(middle.callers).toHaveLength(1));
        // Whoever has called stays on the line. Now the real one begins, at the very same address.
        middle.server.close();
        const real = await Door.open(port), since = performance.now();
        real.meet = (guest, asks) => {
            real.made = { listening_ms: Math.floor(performance.now() - since) };
            return real.proves(guest, asks);
        };
        // They may take their time: what counts is when we have called, not when somebody has picked up.
        await new Promise((resolve) => { setTimeout(resolve, 100); });
        const [caller] = middle.callers;
        if (caller) middle.hand(caller, port);
        await soon(() => expect(links.at(-1)).toBe("up"));
        // It was turned down once, and with the next call we have reached Cortex itself.
        expect(links).toEqual(["down", "up"]);
        expect(real.types.slice(0, 4)).toEqual(["AUTH", "AUTH", "AUTH_PROOF", "IDENTIFY"]);
        await new Promise((resolve) => { setTimeout(resolve, 20); });
        connection.close();
        await real.close();
    });

    it.skipIf(!SIX)("gets nowhere by listening where a name leads as well", async () => {
        const other = await Door.open(0, { host: "::1" });
        other.meet = (guest, asks) => { other.made = { at: `127.0.0.1:${other.port}` }; return other.proves(guest, asks); };
        connection.open(`ws://localhost:${other.port}`);
        await soon(() => expect(other.guests.length).toBeGreaterThan(1));
        connection.close();
        expect([links, other.types.every((type) => type === "AUTH")]).toEqual([["down"], true]);
        await other.close();
    });

    it.each(SIX ? ["127.0.0.1", "::1"] : ["127.0.0.1"])("is not Cortex itself, if somebody calls that by a name: %s", async (host) => {
        const real = await Door.open(0, { host });
        connection.open(`ws://localhost:${real.port}`);
        await soon(() => expect(links).toEqual(["up"]));
        connection.close();
        await real.close();
    });
});

describe("while it lasts", () => {
    beforeEach(async () => {
        connection.open(door.address);
        await soon(() => expect(door.types).toContain("IDENTIFY"));
    });

    it("numbers and dates what it says, and names the question it answers", async () => {
        const [wall, mono] = [Date.now(), Math.floor(performance.now() * 1_000_000)];
        connection.say("CONTEXT_RESPONSE", { a: 1 }, "question-7");
        await soon(() => expect(door.said.map(({ sequence }) => sequence)).toEqual([1, 2, 3, 4]));
        const { sent_at_unix_ms: sent, sent_at_mono_ns: sentMono, ...rest }: Partial<Said> = door.said[3] ?? {};
        expect(rest).toEqual({
            type: "CONTEXT_RESPONSE", payload: { a: 1 }, sequence: 4, correlation_id: "question-7", boot_id: "boot-1",
            protocol_version: "3.0", event_id: expect.stringMatching(/^[0-9a-f-]{36}$/) as string,
        });
        expect([Number(sent) >= wall, Number(sentMono) >= mono]).toEqual([true, true]);
    });

    it("passes on everything it hears, whatever the numbers on it", async () => {
        door.send(door.guests[0], "INTERVENTION_APPLY", { n: 1 }, { sequence: 9 });
        door.send(door.guests[0], "INTERVENTION_APPLY", { n: 2 }, { sequence: 3, correlation_id: "c" });
        await soon(() => expect(heard).toEqual([
            { type: "INTERVENTION_APPLY", payload: { n: 1 }, correlation: null, boot: "epoch-1" },
            { type: "INTERVENTION_APPLY", payload: { n: 2 }, correlation: "c", boot: "epoch-1" },
        ]));
    });

    it("does not say more at once than Cortex takes, or it would hang up", async () => {
        // A letter of these is three bytes long.
        expect(connection.say("CONTEXT_RESPONSE", { text: "文".repeat(LARGEST / 3) })).toBe(false);
        expect(connection.say("CONTEXT_RESPONSE", { text: "文".repeat(LARGEST / 4) })).toBe(true);
        await soon(() => expect(door.said.map(({ type, sequence }) => [type, sequence]).at(-1)).toEqual(["CONTEXT_RESPONSE", 4]));
        expect(links).toEqual(["up"]);
    });

    it("steps over what nobody can read", async () => {
        for (const text of ["{", "7", "null", "[]", '{"type":3,"payload":{}}', '{"type":"DAY_VIEW","payload":[]}']) door.guests[0]?.send(text);
        door.send(door.guests[0], "DAY_VIEW", {}, { correlation_id: 7 });
        await soon(() => expect(heard).toHaveLength(1));
        expect(heard[0]).toMatchObject({ type: "DAY_VIEW", payload: {}, correlation: null });
        expect(links).toEqual(["up"]);
    });
});

describe("when it breaks", () => {
    it("says so, says nothing more, and comes back by itself", async () => {
        connection.open(door.address);
        await soon(() => expect(links).toEqual(["up"]));
        door.epoch = "epoch-2";
        door.guests[0]?.close(1001);
        await soon(() => expect(met).toEqual(["epoch-1", "epoch-2"]));
        expect(links).toEqual(["up", "down", "up"]);
        expect(couldSay).toEqual([false]);
        await soon(() => expect(door.types).toEqual(["AUTH", "AUTH_PROOF", "IDENTIFY", "AUTH", "AUTH_PROOF", "IDENTIFY"]));
    });

    it("takes two signs of life without an answer for the end, and starts anew with whoever answers then", async () => {
        const deaf = await Door.open(0, { autoPong: false });
        connection = line(KEY, { ...QUICK, beat: 200 });
        const asked: WebSocket[] = [];
        deaf.welcome = (guest) => {
            guest.on("ping", () => {
                asked.push(guest);
                if (guest !== deaf.guests[0]) guest.pong();
            });
            deaf.send(guest, "AUTH_OK", {});
        };
        connection.open(deaf.address);
        await soon(() => expect(asked).toHaveLength(6));
        expect(asked.map((guest) => deaf.guests.indexOf(guest))).toEqual([0, 0, 1, 1, 1, 1]);
        expect(links).toEqual(["up", "down", "up"]);
        connection.close();
        await deaf.close();
    });

    it("asks for a sign of life once in a while, however often the line was broken before", async () => {
        connection = line(KEY, { ...QUICK, beat: 300 });
        let beats = 0;
        door.welcome = (guest) => {
            guest.on("ping", () => { beats += 1; });
            door.send(guest, "AUTH_OK", {});
        };
        connection.open(door.address);
        for (let break_ = 1; break_ <= 5; break_ += 1) {
            await soon(() => expect(met).toHaveLength(break_));
            door.guests.at(-1)?.terminate();
        }
        await soon(() => expect(met).toHaveLength(6));
        beats = 0;
        await new Promise((resolve) => { setTimeout(resolve, 1_000); });
        expect(beats).toBeGreaterThan(0);
        // A busy machine only makes them fewer.
        expect(beats).toBeLessThanOrEqual(4);
    });

    it("stays up as long as there are answers, even if every second one gets lost", async () => {
        const forgetful = await Door.open(0, { autoPong: false });
        connection = line(KEY, { ...QUICK, beat: 250 });
        let beats = 0;
        forgetful.welcome = (guest) => {
            guest.on("ping", () => {
                beats += 1;
                if (beats % 2 === 0) guest.pong();
            });
            forgetful.send(guest, "AUTH_OK", {});
        };
        connection.open(forgetful.address);
        await soon(() => expect(beats).toBe(4));
        expect(links).toEqual(["up"]);
        connection.close();
        await forgetful.close();
    });

    describe("and nobody is there", () => {
        const patient: Pace = { ...QUICK, first: 10, longest: 60_000 };

        it("never waits longer than a few seconds, and hurries for as long as a start may take", () => {
            const { first, longest, hurry, greeting, beat } = USUAL_PACE;
            expect([first <= 1_000, longest <= 8_000, hurry >= 60_000, greeting >= 5_000]).toEqual([true, true, true, true]);
            // It is noticed within minutes if Cortex is gone without a word, and its Mac is not kept busy meanwhile.
            expect([beat >= 20_000, 3 * beat <= 120_000]).toEqual([true, true]);
        });

        /** Send so many guests away again, and return how long that took. */
        async function sendAway(count: number): Promise<number> {
            const since = performance.now(), before = door.guests.length;
            door.welcome = (guest) => guest.close(1001);
            await soon(() => expect(door.guests.length).toBeGreaterThanOrEqual(before + count));
            return performance.now() - since;
        }

        it("looks for Cortex ever more rarely", async () => {
            connection = line(KEY, patient);
            connection.open(door.address);
            // 10, 20, 40, 80 and 160 milliseconds lie between six tries. A busy machine only makes it longer.
            expect(await sendAway(6)).toBeGreaterThan(300);
            expect(links).toEqual(["down"]);
        });

        it("starts with short pauses again once it was up", async () => {
            connection = line(KEY, { ...patient, first: 1 });
            const away = sendAway(8);
            connection.open(door.address);
            await away;
            door.welcome = (guest) => door.send(guest, "AUTH_OK", {});
            await soon(() => expect(links).toEqual(["down", "up"]));
            const again = sendAway(6);
            door.guests.at(-1)?.close(1001);
            // If the pauses went on growing from where they were, six of them would take sixteen seconds.
            await again;
        });

        it.each([
            ["looks at once and often after somebody has started it", 60_000, 12, 0],
            ["does so only for a while", 0, 6, 300],
        ])("%s", async (_what, hurry, tries, atLeast) => {
            connection = line(KEY, { ...patient, hurry });
            connection.open(door.address);
            await soon(() => expect(links).toEqual(["up"]));
            const away = sendAway(7);
            door.guests[0]?.close(1001);
            await away;
            // By now it would not try again for a while.
            connection.hurry();
            // With pauses that grow, twelve tries would take twenty seconds.
            expect(await sendAway(tries)).toBeGreaterThan(atLeast);
        });
    });

    it.each([60_000, 300])("looks at once, and once only, when somebody has started it while it was to wait %i ms", async (pause) => {
        door.welcome = (guest) => guest.close(1001);
        connection = line(KEY, { ...QUICK, first: pause, longest: pause });
        connection.open(door.address);
        await soon(() => expect(links).toEqual(["down"]));
        door.welcome = (guest) => door.send(guest, "AUTH_OK", {});
        connection.hurry();
        await soon(() => expect(links).toEqual(["down", "up"]));
        connection.hurry();
        await new Promise((resolve) => { setTimeout(resolve, 400); });
        expect([links, door.guests.length]).toEqual([["down", "up"], 2]);
    });

    it.each([1000, 1001, 1002, 1006, 1008, 1011])("looks again at once, whatever word it broke with (%i): Cortex may only be starting anew", async (code) => {
        connection = line(KEY, { ...QUICK, longest: 60_000 });
        connection.open(door.address);
        await soon(() => expect(links).toEqual(["up"]));
        if (code === 1006) door.guests[0]?.terminate();
        else door.guests[0]?.close(code);
        await soon(() => expect(links).toEqual(["up", "down", "up"]));
    });
});

describe("a line that was let go of", () => {
    it("is not heard any more, not even if its welcome is on the way", async () => {
        const other = await Door.open();
        other.meet = () => undefined;
        const waiting: WebSocket[] = [];
        door.welcome = (guest) => waiting.push(guest);
        connection.open(door.address);
        await soon(() => expect(waiting).toHaveLength(1));
        door.send(waiting[0], "AUTH_OK", {});
        door.send(waiting[0], "DAY_VIEW", {});
        connection.open(other.address);
        await soon(() => expect(other.types).toEqual(["AUTH"]));
        await new Promise((resolve) => { setTimeout(resolve, 50); });
        expect([links, heard, other.types]).toEqual([[], [], ["AUTH"]]);
        connection.close();
        await other.close();
    });

    it("is not opened again after closing", async () => {
        connection.open(door.address);
        await soon(() => expect(links).toEqual(["up"]));
        connection.close();
        expect(links).toEqual(["up", "down"]);
        // Somebody has just pressed "Start Cortex".
        connection.hurry();
        await new Promise((resolve) => { setTimeout(resolve, 5 * QUICK.longest); });
        expect(door.guests).toHaveLength(1);
    });
});

describe("the address", () => {
    it.each(["ws://127.0.0.1:9473", "ws://127.0.0.1", "ws://localhost:9473", "ws://LOCALHOST:1", "ws://127.0.0.1:9500/"])(
        "%s may be that of Cortex", (address) => expect(isHere(address)).toBe(true));

    it.each([
        "ws://10.0.0.5:9473", "ws://cortex.example.com:9473", "ws://127.0.0.1.evil.example:9473", "ws://localhost.evil.example:9473",
        "ws://user@127.0.0.1:9473", "ws://:pw@127.0.0.1:9473", "http://127.0.0.1:9472", "wss://127.0.0.1:9473", "ws://0.0.0.0:9473",
        "ws://[::1]:9473", "ws://127.0.0.2:9473", "not an address", "",
    ])("%s may not", (address) => expect(isHere(address)).toBe(false));
});

describe("the key", () => {
    /** What Cortex calls the file. */
    const [, FILE = "nobody knows"] = /^AUTH_TOKEN_FILENAME = "(.+)"$/m.exec(readFileSync(new URL("../../../libs/auth/local_token.py", import.meta.url), "utf8")) ?? [];
    let home: string;
    beforeEach(() => { home = mkdtempSync(path.join(tmpdir(), "cortex-key-")); });
    afterEach(() => rmSync(home, { recursive: true, force: true }));

    it.each([
        ["what Cortex wrote", `${KEY}\n`, KEY],
        ["the shortest one that Cortex takes for a key", "k".repeat(32), "k".repeat(32)],
        ["nothing, if it is cut short", "k".repeat(31), null],
    ])("is %s", (_what, text, expected) => {
        const folder = path.join(home, "Library", "Application Support", "Cortex");
        mkdirSync(folder, { recursive: true });
        writeFileSync(path.join(folder, FILE), text);
        expect(readKey(home)).toBe(expected);
    });

    it("is nothing before Cortex was ever started", () => expect(readKey(home)).toBeNull());
});
