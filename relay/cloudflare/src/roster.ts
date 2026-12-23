/** Who belongs to a link: a chain of signed statements, as in `cortex/link/roster.py`. */

import { MOST_LOGS, NO_ENTRY } from "./chain";
import { Card, canonical, decode, isBytes, sha256 } from "./envelope";
import {
    isDigest,
    isId,
    isList,
    isObject,
    isWhole,
    type Json,
    type Letter,
    Malformed,
    Refused,
} from "./wire";

/** At one time. */
export const MAX_MACS = 8;

/** The size of a shared key sealed for one Mac. */
export const HANDED_BYTES = 92;

export type Statement = {
    readonly n: number;
    readonly prev: string;
    readonly by: string;
    readonly sig: string;
} & (
    | { readonly adds: Json }
    | { readonly removes: string; readonly last: Json; readonly keys: Letter }
);

/** A chain that was followed from its beginning. */
export class Roster {
    constructor(
        readonly statements: readonly Statement[] = [],
        /** The Macs that belong now. */
        readonly cards: ReadonlyMap<string, Card> = new Map(),
        /** These, and all that ever did. */
        private readonly known: ReadonlySet<string> = new Set(),
    ) {}

    static read(statements: Iterable<Json>): Roster {
        let roster = new Roster();
        for (const statement of statements) {
            roster = roster.after(statement);
        }
        return roster;
    }

    /** The chain and one more statement, if it may stand here. */
    after(statement: Json): Roster {
        checkForm(statement);
        const { by, sig, ...rest } = statement;
        const place = this.statements.length + 1;
        if (statement.n !== place || statement.prev !== this.last()) {
            throw new Refused("out of turn", { n: place });
        }
        // The first Mac is not in the chain yet. It vouches for itself.
        const vouches = "adds" in statement && place === 1;
        const author = vouches ? Card.fromJson(statement.adds) : this.cards.get(by);
        if (author?.mac !== by) {
            throw new Refused("not linked");
        }
        if (!author.signed("roster", canonical({ by, ...rest }), decode(sig))) {
            throw new Malformed("not signed by its author");
        }
        const cards = new Map(this.cards);
        const known = new Set(this.known);
        if ("adds" in statement) {
            const card = Card.fromJson(statement.adds);
            if (known.has(card.mac)) {
                throw new Refused("taken");
            }
            if (cards.size >= MAX_MACS || known.size >= MOST_LOGS) {
                throw new Refused("full");
            }
            cards.set(card.mac, card);
            known.add(card.mac);
        } else {
            if (!cards.delete(statement.removes)) {
                throw new Refused("not linked");
            }
            // A Mac cannot shut itself out, and hands a key to each that stays.
            const handed = Object.keys(statement.keys);
            const toAll = handed.length === cards.size && handed.every((mac) => cards.has(mac));
            if (!cards.has(by) || !toAll) {
                throw new Refused("malformed");
            }
        }
        return new Roster([...this.statements, statement], cards, known);
    }

    private last(): string {
        const last = this.statements.at(-1);
        return last === undefined ? NO_ENTRY : sha256(canonical(last)).toString("hex");
    }
}

/** Exactly the fields of one kind, each of its exact size. */
function checkForm(statement: Json): asserts statement is Statement {
    const { n, prev, by, sig, adds, removes, last, keys } = isObject(statement) ? statement : {};
    const names = isObject(statement) ? Object.keys(statement).sort().join(" ") : "";
    let sound = isWhole(n) && isDigest(prev) && isId(by) && isBytes(sig, 64);
    if (names === "adds by n prev sig") {
        Card.fromJson(adds);
    } else if (names === "by keys last n prev removes sig") {
        const [seq, digest, ...more] = isList(last) ? last : [];
        sound &&= isId(removes) && isWhole(seq) && isDigest(digest) && more.length === 0;
        sound &&=
            isObject(keys) &&
            Object.entries(keys).every(([mac, key]) => isId(mac) && isBytes(key, HANDED_BYTES));
    } else {
        sound = false;
    }
    if (!sound) {
        throw new Malformed("not a statement");
    }
}
