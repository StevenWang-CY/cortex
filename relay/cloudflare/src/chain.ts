/** One line of a Mac's log, as far as a relay can judge it: `cortex/link/chain.py`. */

import { type Card, canonical, decode, sha256 } from "./envelope";
import { Stamp } from "./stamps";
import { field, isDigest, isId, isObject, isWhole, type Json, Malformed, maybe } from "./wire";

export const NO_ENTRY = "0".repeat(64);

/** More Macs than anyone will ever have linked, counting those that left. */
export const MOST_LOGS = 64;

/** A line in a log: numbered, tied to the one before it, sealed and signed. */
export class Entry {
    private constructor(
        readonly space: string,
        readonly mac: string,
        readonly seq: number,
        readonly previous: string,
        private readonly at: Stamp,
        private readonly epoch: number,
        readonly sealed: Buffer,
        private readonly signature: Buffer,
        /** Set on a checkpoint: everything up to here is contained in it. */
        readonly covers: ReadonlyMap<string, number> | null,
    ) {}

    static fromJson(value: Json): Entry {
        const covers = maybe(value, "covers");
        if (field(value, "v") !== 1) {
            throw new Malformed("unknown entry version");
        }
        const entry = new Entry(
            id(field(value, "space")),
            id(field(value, "mac")),
            count(field(value, "seq")),
            digest(field(value, "prev")),
            Stamp.fromJson(field(value, "at")),
            count(field(value, "epoch")),
            decode(field(value, "box")),
            decode(field(value, "sig")),
            covers === null ? null : places(covers),
        );
        if (
            entry.seq < 1 ||
            entry.at.mac !== entry.mac ||
            (entry.covers?.size ?? 0) > MOST_LOGS ||
            // Anything more would be something the signature does not cover.
            Object.keys(value as object).length !== (entry.covers === null ? 9 : 10)
        ) {
            throw new Malformed("malformed entry");
        }
        return entry;
    }

    get digest(): string {
        return sha256(this.signedPart()).toString("hex");
    }

    isSignedBy(card: Card): boolean {
        return card.mac === this.mac && card.signed("entry", this.signedPart(), this.signature);
    }

    private signedPart(): Buffer {
        const header = {
            v: 1,
            space: this.space,
            mac: this.mac,
            seq: this.seq,
            prev: this.previous,
            at: this.at.toJson(),
            epoch: this.epoch,
            ...(this.covers === null ? {} : { covers: this.covers }),
        };
        return Buffer.concat([canonical(header), Buffer.from("\n"), this.sealed]);
    }
}

function id(value: Json): string {
    if (!isId(value)) {
        throw new Malformed("malformed name");
    }
    return value;
}

function digest(value: Json): string {
    if (!isDigest(value)) {
        throw new Malformed("malformed fingerprint");
    }
    return value;
}

function count(value: Json): number {
    if (!isWhole(value)) {
        throw new Malformed("malformed number");
    }
    return value;
}

function places(value: Json): ReadonlyMap<string, number> {
    if (!isObject(value)) {
        throw new Malformed("expected an object");
    }
    return new Map(Object.entries(value).map(([mac, seq]) => [id(mac), count(seq)]));
}
