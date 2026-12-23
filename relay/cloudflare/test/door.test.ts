/** What the Worker decides before any object is woken. */

import { env } from "cloudflare:workers";
import { describe, expect, it } from "vitest";
import { SHORTEST_KEY } from "../src/limits";
import { contract } from "./contract";
import { ask, Line, linkTo, newId } from "./mac";

/** Objects that must not be woken. */
const asleep = { LINK: undefined, MEETING: undefined };
/** What somebody shows who has no door key. */
const nothing = { Authorization: "" };

async function answer(...asked: Parameters<typeof ask>): Promise<[number, string]> {
    const response = await ask(...asked);
    return [response.status, (await response.text()).trim()];
}

it("says what it is, and serves nothing else", async () => {
    const plain = { headers: { Upgrade: "" }, bindings: asleep };
    expect(await answer("/", plain)).toEqual([200, contract.door.sentence.trim()]);
    const id = newId();
    for (const path of [
        "/?a",
        "/health",
        "/v1/link/",
        `/v1/link/${id.toUpperCase()}G`,
        `/v1/link/${id}0`,
        `/v1/link/${id}/`,
        `/v1/meet/${id}`,
        `/v1/meet/${id}?as=spy`,
        `/v1/meet/${id}?as=host&x=1`,
    ]) {
        expect([path, ...(await answer(path, { bindings: asleep }))]).toEqual([path, 404, "nothing here"]);
    }
    expect((await answer("/", { method: "POST", bindings: asleep }))[0]).toBe(404);
    // This is how a person finds out whether a Mac would get in.
    expect((await answer(linkTo(id), plain))[0]).toBe(426);
});

describe("the door key", () => {
    it("keeps strangers out before anything is woken", async () => {
        const key = env.DOOR_KEY;
        for (const shown of ["", "Bearer ", "Bearer wrong", `Bearer ${key}x`, String(key)]) {
            for (const path of [linkTo(newId()), `/v1/meet/${newId()}?as=host`]) {
                const headers = { Authorization: shown };
                expect(await answer(path, { headers, bindings: asleep })).toEqual([401, "door key needed"]);
            }
        }
    });

    it("lets in who knows it, and a guest only where a host waits", async () => {
        const place = `/v1/meet/${newId()}`;
        expect((await ask(linkTo(newId()))).status).toBe(101);
        expect(await answer(`${place}?as=guest`, { headers: nothing })).toEqual([404, "nobody there"]);
        await Line.open(`${place}?as=host`);
        await Line.open(`${place}?as=guest`, { headers: nothing });
    });

    it("lets nobody in until there is one that is hard to guess", async () => {
        const place = `/v1/meet/${newId()}`;
        await Line.open(`${place}?as=host`);
        for (const key of [undefined, "", "x".repeat(SHORTEST_KEY - 1)]) {
            const bindings = { ...asleep, DOOR_KEY: key };
            const headers = { Authorization: `Bearer ${key ?? ""}` };
            for (const path of [linkTo(newId()), `${place}?as=host`, `${place}?as=guest`]) {
                expect(await answer(path, { headers, bindings })).toEqual([503, "no door key set"]);
            }
        }
        const bindings = { DOOR_KEY: "x".repeat(SHORTEST_KEY) };
        const headers = { Authorization: `Bearer ${bindings.DOOR_KEY}` };
        expect((await ask(linkTo(newId()), { headers, bindings })).status).toBe(101);
    });
});

it("is not for web pages", async () => {
    const headers = { Origin: "https://example.org" };
    expect((await answer(linkTo(newId()), { headers, bindings: asleep }))[0]).toBe(403);
});

it("lets one address come in only so often, and one home counts as one address", async () => {
    const most = contract.door.visits_a_minute;
    const visit = async (way: string, address: string, more: Record<string, string> = {}) =>
        (await ask(way, { headers: { "CF-Connecting-IP": address, ...more } })).status;
    const home = "2001:db8:1:2::1";
    const guest = (): Promise<number> => visit(`/v1/meet/${newId()}?as=guest`, home, nothing);
    // Whoever has no business here, or shows no key, uses up nothing of it.
    for (let knocks = 0; knocks <= most; knocks += 1) {
        expect(await visit(linkTo(newId()), home, { Origin: "https://example.org" })).toBe(403);
        expect(await visit(linkTo(newId()), home, nothing)).toBe(401);
    }
    for (let guests = 0; guests < most; guests += 1) {
        expect(await guest()).toBe(404);
    }
    expect(await guest()).toBe(429);
    for (let visits = 0; visits < most; visits += 1) {
        expect(await visit(linkTo(newId()), `2001:db8:1:2::${visits.toString(16)}`)).toBe(101);
    }
    expect(await visit(linkTo(newId()), "2001:db8:1:2:ffff:ffff:ffff:ffff")).toBe(429);
    expect(await visit(linkTo(newId()), "2001:db8:1:3::1")).toBe(101);
});
