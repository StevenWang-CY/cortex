/** One link in a real Durable Object, with real connections and very little sleep. */

import { evictDurableObject, runDurableObjectAlarm, runInDurableObject } from "cloudflare:test";
import { env } from "cloudflare:workers";
import { expect, it, vi } from "vitest";
import {
    CHARS_A_MINUTE,
    HELLO_CHARS,
    HELLO_MS,
    LETTERS_A_MINUTE,
    LINES_A_LINK,
    MOST_PARTS,
    UNREAD_CHARS,
} from "../src/limits";
import { FLOOR_MS, HEAD_MS } from "../src/relay";
import { MAX_FRAME_CHARS } from "../src/wire";
import { ask, Line, linkTo, Mac, newId } from "./mac";

const stubOf = (space: string) => env.LINK.getByName(space);

/** The relay's end of a Mac's connection. */
function socketOf(ctx: DurableObjectState, mac: Mac): WebSocket {
    return ctx.getWebSockets().find((socket) => {
        const { known } = socket.deserializeAttachment() as { known: string[] };
        return known[2] === mac.id;
    }) as WebSocket;
}

async function twoMacs(): Promise<{ space: string; book: Mac; studio: Mac; lines: [Line, Line] }> {
    const [space, book, studio] = [newId(), new Mac(), new Mac()];
    const first = await book.connect(space, true);
    await book.letIn(first, studio);
    return { space, book, studio, lines: [first, await studio.connect(space)] };
}

it("remembers its connections and its records while it sleeps", async () => {
    const { space, book, lines } = await twoMacs();
    const [ours, theirs] = lines;
    await evictDurableObject(stubOf(space));
    book.append(ours, space);
    expect(await ours.hear("kept")).toMatchObject({ seq: 1 });
    expect(await theirs.hear("entries")).toMatchObject({ entries: [{ mac: book.id, seq: 1 }] });
    await evictDurableObject(stubOf(space));
    theirs.say({ op: "fetch", after: {}, n: 7 });
    expect(await theirs.hear("entries")).toMatchObject({ entries: [{ seq: 1 }], more: false, n: 7 });
});

it("keeps where somebody left off for one day, whoever is there", async () => {
    const { space, book, lines } = await twoMacs();
    const [ours, theirs] = lines, stub = stubOf(space);
    const kept = () => runInDurableObject(stub, async (_, { storage }) =>
        [storage.kv.get("head") !== undefined, await storage.getAlarm()] as const);
    expect(await kept()).toEqual([false, null]);
    ours.say({ op: "floor", idle_ms: 0, n: 1 });
    const { token } = await ours.hear("floor");
    const before = Date.now();
    ours.say({ op: "head", mac: book.id, token: token ?? null, epoch: 1, box: "aa", sig: "bb" });
    await theirs.hear("head");
    const [there, until] = await kept();
    expect(there).toBe(true);
    expect(until).toBeGreaterThanOrEqual(before + HEAD_MS);
    expect(await runDurableObjectAlarm(stub)).toBe(true);
    expect(await kept()).toEqual([false, null]);
    // Its memory has forgotten it as well.
    expect((await book.connect(space, true)).welcome).toMatchObject({ head: null });
});

it("notices when somebody leaves, although that is what wakes it", async () => {
    const { space, book, lines } = await twoMacs();
    const [ours, theirs] = lines;
    await ours.hear("presence");
    await evictDurableObject(stubOf(space));
    theirs.socket.close(1000, "");
    expect(await ours.hear("presence")).toMatchObject({ here: [book.id] });
    expect(await theirs.goodbye()).toEqual([1000, ""]);
});

it("goes on counting time while it sleeps", async () => {
    const { space, book, studio, lines } = await twoMacs();
    const [ours, theirs] = lines;
    ours.say({ op: "floor", idle_ms: 0, n: 1 });
    expect(await theirs.hear("floor")).toMatchObject({ holder: book.id });
    vi.useFakeTimers({ toFake: ["Date"] });
    try {
        await evictDurableObject(stubOf(space));
        vi.advanceTimersByTime(FLOOR_MS);
        theirs.say({ op: "floor", idle_ms: 0, n: 1 });
        expect(await theirs.hear("floor")).toMatchObject({ holder: studio.id });
    } finally {
        vi.useRealTimers();
    }
});

it("waits for nobody who does not read", async () => {
    const { space, book, studio, lines } = await twoMacs();
    const [ours, theirs] = lines;
    await ours.hear("presence");
    await runInDurableObject(stubOf(space), (_, ctx) => {
        Object.defineProperty(socketOf(ctx, studio), "bufferedAmount", { value: UNREAD_CHARS + 1 });
    });
    book.append(ours, space);
    expect(await ours.hear("kept")).toMatchObject({ seq: 1 });
    expect(await ours.hear("presence")).toMatchObject({ here: [book.id] });
    expect(await theirs.goodbye()).toEqual([1013, "did not read"]);
});

it("hangs up on the old connection of a Mac that comes back", async () => {
    const { space, studio, lines } = await twoMacs();
    await evictDurableObject(stubOf(space));
    const again = await studio.connect(space);
    expect(await lines[1].goodbye()).toEqual([1000, ""]);
    // What the old one still says does not count any more.
    again.say({ op: "floor", idle_ms: 0, n: 1 });
    expect(await again.hear("floor")).toMatchObject({ holder: studio.id });
});

it("does not hear a Mac that was shut out, whatever was still on its way", async () => {
    const { space, book, studio, lines } = await twoMacs();
    const [ours, theirs] = lines;
    const socket = await runInDurableObject(stubOf(space), (_, ctx) => socketOf(ctx, studio));
    await book.shutOut(ours, studio);
    expect(await theirs.goodbye()).toEqual([1000, ""]);
    await runInDurableObject(stubOf(space), (link) => {
        link["relay"] = null; // it slept in between
        link.webSocketMessage(socket, '{"idle_ms":0,"n":1,"op":"floor"}');
    });
    ours.say({ op: "floor", idle_ms: 0, n: 1 });
    expect(await ours.hear("floor")).toMatchObject({ holder: book.id, token: 1 });
});

it("says nothing about what it could not keep", async () => {
    const { space, book, lines } = await twoMacs();
    const [ours, theirs] = lines;
    await ours.hear("presence");
    const quiet = vi.spyOn(console, "error").mockImplementation(() => {});
    await runInDurableObject(stubOf(space), (_, { storage }) => {
        vi.spyOn(storage, "transactionSync").mockImplementationOnce(() => {
            throw new RangeError(`no room for ${space}`);
        });
    });
    book.append(ours, space);
    expect(await ours.goodbye()).toEqual([1011, "something went wrong here"]);
    expect(ours.heard).toEqual([]);
    expect(quiet.mock.calls).toEqual([["RangeError"]]);
    // It forgot it as well, instead of counting on what only it knew.
    const again = await book.connect(space, true);
    book.append(again, space);
    expect(await again.hear("kept")).toMatchObject({ seq: 1 });
    expect(await theirs.hear("entries")).toMatchObject({ entries: [{ seq: 1 }] });
});

it("keeps nothing for strangers", async () => {
    const space = newId();
    const line = await Line.open(linkTo(space));
    line.say({ op: "hello", mac: newId(), proof: "", token: 0 });
    expect(await line.hear("refused")).toMatchObject({ why: "not linked" });
    expect(await line.goodbye()).toEqual([1000, ""]);
    await runInDurableObject(stubOf(space), (_, { storage }) => {
        expect([...storage.kv.list()]).toEqual([]);
    });
});

/** A letter of this length that says nothing anybody understands. */
const word = (chars: number): string => `{"op":"${"x".repeat(chars - 9)}"}`;
const longest = word(MAX_FRAME_CHARS);

it.each([
    ["nonsense", "nonsense", [1007, "not a letter"]],
    ["bytes", new Uint8Array([123, 125]), [1007, "not a letter"]],
    ["another way to write it", '{"op": "floor"}', [1007, "not a letter"]],
    ["very many things at once", `{"a":[${"0,".repeat(MOST_PARTS)}0]}`, [1007, "not a letter"]],
    ["too much", word(MAX_FRAME_CHARS + 1), [1009, "too long"]],
])("ends a connection that says %s", async (_, said, goodbye) => {
    const line = await new Mac().connect(newId(), true);
    line.say({ op: "sing" });
    expect(await line.hear("refused")).toMatchObject({ why: "unknown" });
    line.socket.send(said);
    expect(await line.goodbye()).toEqual(goodbye);
});

it("hears few words from somebody who has not said who they are", async () => {
    for (const [chars, goodbye] of [
        [HELLO_CHARS, [1000, ""]],
        [HELLO_CHARS + 1, [1009, "too long"]],
    ] as const) {
        const line = await Line.open(linkTo(newId()));
        line.socket.send(word(chars));
        expect(await line.goodbye()).toEqual(goodbye);
    }
});

it.each([
    ["letters", '{"op":"sing"}', LETTERS_A_MINUTE],
    ["characters", longest, CHARS_A_MINUTE / longest.length],
])("sends away whoever says too many %s at once, but lets them come back", async (_, letter, most) => {
    const [space, mac] = [newId(), new Mac()];
    const line = await mac.connect(space, true); // the greeting counts as well
    await runInDurableObject(stubOf(space), (link, ctx) => {
        const [socket] = ctx.getWebSockets() as [WebSocket];
        for (let said = 1; said < most; said += 1) {
            link.webSocketMessage(socket, letter);
        }
    });
    expect(line.closed).toBeNull();
    line.socket.send(letter);
    expect(await line.goodbye()).toEqual([1008, "too much at once"]);
    const again = await mac.connect(space, true);
    again.say({ op: "floor", idle_ms: 0, n: 2 });
    expect(await again.hear("floor")).toMatchObject({ holder: mac.id });
});

it("waits ten seconds for somebody to say who they are, and no longer", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
        const space = newId();
        const mac = await new Mac().connect(space, true);
        const silent = await Line.open(linkTo(space));
        const pass = (ms: number) =>
            runInDurableObject(stubOf(space), () => {
                vi.advanceTimersByTime(ms);
            });
        await pass(HELLO_MS - 1);
        expect(silent.closed).toBeNull();
        await pass(1);
        vi.useRealTimers();
        expect(await silent.goodbye()).toEqual([1008, "said nothing"]);
        mac.say({ op: "sing" });
        expect(await mac.hear("refused")).toMatchObject({ why: "unknown" });
    } finally {
        vi.useRealTimers();
    }
});

it("has room for more connections than a link ever needs, but not for any number", async () => {
    const space = newId();
    for (let lines = 0; lines < LINES_A_LINK; lines += 1) {
        await Line.open(linkTo(space));
    }
    expect((await ask(linkTo(space))).status).toBe(429);
});
