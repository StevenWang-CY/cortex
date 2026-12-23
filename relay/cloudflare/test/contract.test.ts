/** The port answers exactly as the reference in `cortex/link` did. */

import { evictDurableObject, runInDurableObject } from "cloudflare:test";
import { env } from "cloudflare:workers";
import { describe, expect, it } from "vitest";
import * as chain from "../src/chain";
import * as envelope from "../src/envelope";
import * as host from "../src/limits";
import * as meeting from "../src/meeting";
import { Records } from "../src/records";
import * as relay from "../src/relay";
import * as roster from "../src/roster";
import * as wire from "../src/wire";
import { contract, misled, misread, type Shelf, Telling, tell } from "./contract";
import { newId } from "./mac";

const port = { ...relay, ...meeting, ...wire };

/** The storage of a real Durable Object. */
class Stored extends Records implements Shelf {
    constructor(private readonly place: DurableObjectStorage) {
        super(place);
    }

    all(): Iterable<readonly [string, string]> {
        return this.place.kv.list<string>();
    }
}

describe.each(contract.relay)("$story.name", (told) => {
    it("one relay answers as recorded", () => {
        expect(tell(told, port)).toBeNull();
    });

    it("so does one that is built again before every step", () => {
        expect(tell(told, port, true)).toBeNull();
    });

    it("so does one in an object that is thrown out of memory all the time", async () => {
        const telling = new Telling(told, port, true);
        const stub = env.LINK.getByName(newId());
        while (!telling.over) {
            const wrong = await runInDurableObject(stub, (_, { storage }) => {
                for (let step = 0; step < 5 && !telling.over; step += 1) {
                    const wrong = telling.next(new Stored(storage));
                    if (wrong !== null) {
                        return wrong;
                    }
                }
                return null;
            });
            expect(wrong).toBeNull();
            await evictDurableObject(stub);
        }
    });
});

it("reads the same frames, and refuses the same", () => {
    expect(misread(port)).toEqual([]);
});

it("holds a meeting in the same way", () => {
    expect(misled(port)).toBeNull();
});

it("has the same limits", () => {
    const modules: { [name: string]: object } = {
        wire,
        envelope,
        meeting,
        relay,
        server: host,
        roster: { ...roster, ...chain },
    };
    for (const [name, limits] of Object.entries(contract.limits)) {
        expect(modules[name]).toMatchObject(limits);
    }
});
