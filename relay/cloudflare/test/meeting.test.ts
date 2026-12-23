/** The place where two Macs first meet, asleep most of the time. */

import { evictDurableObject, runDurableObjectAlarm, runInDurableObject } from "cloudflare:test";
import { env } from "cloudflare:workers";
import { expect, it } from "vitest";
import { MAX_LETTER_CHARS, MAX_LETTERS, MEETING_MS } from "../src/meeting";
import { ask, Line, newId } from "./mac";

const letter = (box: string) => ({ op: "letter", box });

async function hosted(): Promise<{ place: string; sleep: () => Promise<void>; host: Line; stub: DurableObjectStub }> {
    const mailbox = newId();
    const place = `/v1/meet/${mailbox}`;
    const stub = env.MEETING.getByName(mailbox);
    const host = await Line.open(`${place}?as=host`);
    return { place, host, stub, sleep: () => evictDurableObject(stub) };
}

const refusal = async (path: string): Promise<[number, string]> => {
    const response = await ask(path);
    return [response.status, (await response.text()).trim()];
};

it("has one host and one guest, and passes their letters on", async () => {
    const { place, host, sleep } = await hosted();
    await sleep();
    expect(await refusal(`${place}?as=host`)).toEqual([409, "taken"]);
    const guest = await Line.open(`${place}?as=guest`);
    await sleep();
    expect(await refusal(`${place}?as=guest`)).toEqual([409, "taken"]);
    guest.say(letter("may I?"));
    expect(await host.hear("letter")).toEqual(letter("may I?"));
    await sleep();
    host.say(letter("yes"));
    host.socket.close(1000, "");
    expect(await guest.hear("letter")).toEqual(letter("yes"));
    expect(await guest.goodbye()).toEqual([1000, "nobody there"]);
    expect(await refusal(`${place}?as=guest`)).toEqual([404, "nobody there"]);
});

it("counts the letters of both, even if it slept in between", async () => {
    const { place, host, sleep } = await hosted();
    const guest = await Line.open(`${place}?as=guest`);
    for (let number = 0; number < MAX_LETTERS; number += 1) {
        const [from, to] = number % 2 === 0 ? [guest, host] : [host, guest];
        from.say(letter(`${number}`));
        await to.hear("letter");
        await sleep();
    }
    guest.say(letter("one too many"));
    expect(await guest.goodbye()).toEqual([1008, "refused"]);
});

it("tells a sender that nobody got the letter", async () => {
    const { host } = await hosted();
    host.say(letter("hello?"));
    expect(await host.goodbye()).toEqual([1008, "nobody there"]);
});

it("refuses what is no letter for a meeting", async () => {
    const { place } = await hosted();
    const guest = await Line.open(`${place}?as=guest`);
    guest.say(letter("x".repeat(MAX_LETTER_CHARS + 1)));
    expect(await guest.goodbye()).toEqual([1008, "refused"]);
});

it("is over after ten minutes, and leaves nothing behind", async () => {
    const { place, host, stub, sleep } = await hosted();
    const guest = await Line.open(`${place}?as=guest`);
    await sleep();
    const rings = await runInDurableObject(stub, (_, { storage }) => storage.getAlarm());
    expect(Math.abs(Number(rings) - Date.now() - MEETING_MS)).toBeLessThan(5_000);
    expect(await runDurableObjectAlarm(stub)).toBe(true);
    expect(await host.goodbye()).toEqual([1000, "over"]);
    expect(await guest.goodbye()).toEqual([1000, "over"]);
    await runInDurableObject(stub, (_, { storage }) => {
        expect([...storage.kv.list()]).toEqual([]);
    });
});
