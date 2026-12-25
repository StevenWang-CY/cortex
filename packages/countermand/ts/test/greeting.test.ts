/** Both sides know the key of this Mac, and neither says it. Cortex is played here, by the book that it writes itself. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Greeting, textOf, whyClosed } from "@shared/wire/greeting";
import { greetings } from "../../../../contracts/greeting.json";
import { answerTo, hmac, type Made } from "./other-side";

const KEY = "0123456789abcdef".repeat(4), AT = "127.0.0.1:9473";

/** What Cortex answers to this greeting, or somebody else who has nearly all of what it takes. */
const proves = async (greeting: Greeting, other: Made = {}) => (await answerTo({ ...greeting.asks }, { key: KEY, at: AT, ...other })).says;

describe("what both sides say", () => {
    it.each(greetings)("is the same to the letter when $what", async ({ key, agreed, cortex, client }) => {
        expect(textOf("cortex", agreed)).toBe(cortex.text);
        expect(textOf("client", agreed)).toBe(client.text);
        expect(await hmac(key, cortex.text)).toBe(cortex.proof);
        // The number that we make up is another one each time. Here it has to be the one that was written down.
        const drawn = vi.spyOn(crypto, "getRandomValues").mockImplementation((into) => {
            (into as unknown as Uint8Array).set(agreed.client_nonce.match(/../g)?.map((pair) => Number.parseInt(pair, 16)) ?? []);
            return into;
        });
        const measured = vi.spyOn(performance, "now").mockReturnValue(0);
        const greeting = new Greeting();
        expect(greeting.asks.nonce).toBe(agreed.client_nonce);
        const said = { selected_protocol_version: agreed.version, nonce: agreed.cortex_nonce, listening_ms: agreed.listening_ms, proof: cortex.proof };
        expect(await greeting.answer(said, key, agreed.at)).toEqual({ proof: client.proof });
        for (const spy of [drawn, measured]) spy.mockRestore();
    });
});

describe("our first word", () => {
    it("is a number that nobody could know, and what we speak, and nothing of the key", () => {
        const words = Array.from({ length: 100 }, () => new Greeting().asks);
        expect(new Set(words.map(({ nonce }) => nonce)).size).toBe(100);
        for (const word of words) expect(word).toEqual({ nonce: expect.stringMatching(/^[0-9a-f]{64}$/) as string, supported_protocol_versions: ["3.0"] });
    });
});

describe("a proof", () => {
    it("that is right is answered with ours", async () => {
        const greeting = new Greeting(), { says, wants } = await answerTo({ ...greeting.asks }, { key: KEY, at: AT });
        expect(await greeting.answer(says, KEY, AT)).toEqual({ proof: wants });
    });

    it.each<readonly [string, Made]>([
        ["made with another key", { key: "f".repeat(64) }],
        ["made with an old one", { key: `${KEY.slice(1)}0` }],
        ["of our own side", { side: "client" }],
        ["for another greeting", { client_nonce: "a".repeat(64) }],
        ["for another place: somebody hands on what the real one says", { at: "127.0.0.1:19473" }],
        ["for the same port of another address", { at: "[::1]:9473" }],
        ["for an older version", { version: "2.0" }],
        ["for a version that we do not speak", { version: "3.1" }],
        ["of somebody who was not there yet when we called", { listening_ms: 0 }],
    ])("%s gets no answer", async (_, other) => {
        const greeting = new Greeting(), said = await proves(greeting, other);
        await new Promise((resolve) => { setTimeout(resolve, 5); });
        expect(await greeting.answer(said, KEY, AT)).toBeNull();
    });

    it("is nothing if a part of it is missing, or something else than it should be", async () => {
        const greeting = new Greeting(), said = await proves(greeting);
        for (const name of Object.keys(said)) {
            for (const wrong of [undefined, null, "", 7, "z".repeat(64), [], {}, `${String(said[name])} `]) expect(await greeting.answer({ ...said, [name]: wrong }, KEY, AT)).toBeNull();
        }
        expect(await greeting.answer({}, KEY, AT)).toBeNull();
        expect(await greeting.answer({ ...said, proof: String(said.proof).toUpperCase() }, KEY, AT)).toBeNull();
        expect(await greeting.answer(said, KEY, AT)).not.toBeNull();
    });
});

describe("whoever picks up has to have been there when we called", () => {
    beforeEach(() => { vi.useFakeTimers(); });
    afterEach(() => { vi.useRealTimers(); });

    it.each([[10_000, true], [9_999, false]] as const)("called ten seconds ago, there for %i ms: %s", async (listening_ms, right) => {
        const greeting = new Greeting(), said = await proves(greeting, { listening_ms });
        vi.advanceTimersByTime(10_000);
        expect(await greeting.answer(said, KEY, AT) !== null).toBe(right);
    });
});

it.each([[1002, "outdated"], [1008, "refused"], [1011, "refused"], [1000, "down"], [1001, "down"], [1006, "down"], [1012, "down"]] as const)(
    "a greeting that ends with %i means %s", (code, why) => {
        expect(whyClosed(code)).toBe(why);
    });
