/** When something was written, in an order all Macs agree on: `cortex/link/stamps.py`. */

import { compare, isList, type Json, Malformed } from "./wire";

const MAX_TICK = 1 << 20;

/** One moment. Stamps are totally ordered; the Mac's name breaks ties. */
export class Stamp {
    private constructor(
        readonly wallMs: number,
        readonly tick: number,
        readonly mac: string,
    ) {}

    static fromJson(value: Json): Stamp {
        const [wallMs, tick, mac] = isList(value) && value.length === 3 ? value : [];
        if (
            typeof wallMs !== "number" ||
            typeof tick !== "number" ||
            typeof mac !== "string" ||
            wallMs < 0 ||
            tick < 0 ||
            tick >= MAX_TICK ||
            mac === ""
        ) {
            throw new Malformed("malformed stamp");
        }
        return new Stamp(wallMs, tick, mac);
    }

    toJson(): Json {
        return [this.wallMs, this.tick, this.mac];
    }

    isAfter(other: Stamp): boolean {
        const difference =
            this.wallMs - other.wallMs || this.tick - other.tick || compare(this.mac, other.mac);
        return difference > 0;
    }
}
