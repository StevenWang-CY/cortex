/** What would make the contract too long: the whole life of a link. */

import { expect, it } from "vitest";
import { MOST_LOGS, NO_ENTRY } from "../src/chain";
import { encode } from "../src/envelope";
import { HANDED_BYTES, MAX_MACS, Roster } from "../src/roster";
import type { Json, Letter } from "../src/wire";
import { fingerprint, Mac } from "./mac";

it("never lets in more than sixty-four Macs, those that left included", () => {
    const founder = new Mac();
    let roster = Roster.read([founder.founding]);
    const say = (content: Letter): void => {
        const last = fingerprint(roster.statements.at(-1) as Json);
        roster = roster.after(founder.statement(roster.statements.length + 1, last, content));
    };
    const letOneIn = (): void => say({ adds: new Mac().card });
    const shutOneOut = (): void => {
        const [, gone, ...others] = roster.cards.keys();
        const key = encode(Buffer.alloc(HANDED_BYTES));
        const keys = Object.fromEntries([founder.id, ...others].map((mac) => [mac, key]));
        say({ removes: gone as string, last: [0, NO_ENTRY], keys });
    };
    for (let known = 1; known < MOST_LOGS; known += 1) {
        if (roster.cards.size === MAX_MACS) {
            shutOneOut();
        }
        letOneIn();
    }
    shutOneOut();
    expect(letOneIn).toThrow("full");
});
