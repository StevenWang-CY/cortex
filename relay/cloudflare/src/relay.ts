/**
 * The relay: one small, forgetful clerk between a person's Macs.
 *
 * This is `cortex/link/relay.py` in TypeScript, handler by handler and check by
 * check. The Python file is the reference: the simulator runs it, and the reasons
 * behind each rule are written there and not repeated here. `contracts/link`
 * records what it answered in many situations; this file has to give the same
 * answers, to the character.
 *
 * Nothing in here waits for anything, so a Durable Object can read, decide and
 * write within one event, and no other event comes in between.
 */

import { randomBytes } from "node:crypto";
import { Entry, NO_ENTRY } from "./chain";
import { type Card, canonical, decode, MAX_SEALED_BYTES } from "./envelope";
import { Roster, type Statement } from "./roster";
import { Stamp } from "./stamps";
import {
    field,
    isId,
    isList,
    isObject,
    isWhole,
    type Json,
    type Letter,
    length,
    Malformed,
    maybe,
    pack,
    Refused,
} from "./wire";

export const PROTOCOL = 1;
export const FLOOR_MS = 90_000;
export const ACTIVE_MS = 15_000;
export const LEAD_MS = 10_000;
export const HEAD_MS = 24 * 3_600_000;

export const MAX_HOLD_MS = 24 * 3_600_000;
export const MAX_WINDOW_MS = 25 * 3_600_000;
export const MAX_TOKEN = 2 ** 52;
export const MAX_HEAD_CHARS = 64 * 1024;
export const MAX_USED = 64;
export const PAGE_CHARS = 256 * 1024;
export const ABSENT_MS = 30 * 86_400_000;

const MAX_PLACES = 64;
const MAX_WORD_CHARS = 128;

/** How far each log goes, by the name of its Mac. */
type Places = ReadonlyMap<string, number>;
type Tip = readonly [seq: number, digest: string];
type Covers = { readonly by: string; readonly seq: number; readonly upto: Places };
type Floor = {
    readonly holder: string | null;
    readonly token: number;
    readonly until: number;
    readonly touched: number;
};
/** The holder when there may be one that these records do not know. */
const UNKNOWN = "?";
const NOBODY: Floor = { holder: null, token: 0, until: 0, touched: 0 };

type Head = {
    readonly mac: string;
    readonly token: number;
    readonly epoch: number;
    readonly box: string;
    readonly sig: string;
    readonly at: number;
};
type Share = {
    readonly units: number;
    readonly until: number;
    readonly window: number;
    readonly tail: readonly (readonly [units: number, end: number])[];
    readonly n: number;
};
type Limit = readonly [units: number, since: Json];

/** Stored entries somebody waits for: those after the given places. */
export type Page = {
    readonly line: string;
    readonly after: Places;
    /** Set if it is this one log alone. */
    readonly only: string | null;
    /** The number of the question. It is answered even if there is nothing to send. */
    readonly n: number | null;
};

/** Store `keep`, all of it or none. Then `send`, then `pages`, then `close`. */
export class Outcome {
    /** Records to write, by key. `null` removes one. */
    readonly keep: Map<string, Json>;
    readonly send: [line: string, letter: Json][] = [];
    readonly pages: Page[] = [];
    readonly close: string[] = [];

    constructor(keep: ReadonlyMap<string, Json> = new Map()) {
        this.keep = new Map(keep);
    }
}

/** What {@link Relay.resume} needs to know about a connection. */
export type Known = readonly [nonce: string, audience: string, mac: string | null];

/** One open connection. */
type Line = { readonly nonce: string; readonly audience: string; mac: string | null };

/** The clerk for one link. */
export class Relay {
    private readonly nonce: () => string;
    private readonly absentMs: number;
    private unwatched: boolean;
    private readonly lines = new Map<string, Line>();

    /** Time that is known to have passed. */
    private passed = 0;
    /** What the clock said last. */
    private wall = 0;
    private roster = new Roster();
    private tips = new Map<string, Tip>();
    private base = new Map<string, number>();
    private covers: Covers | null = null;
    private have = new Map<string, Places>();
    private seen = new Map<string, number>();
    private floor: Floor = NOBODY;
    private head: Head | null = null;
    private shares = new Map<string, Share>();
    private limits = new Map<string, Limit>();

    /**
     * Take up the records. `unwatched`: this is a new start of the host, and until
     * now nobody was counting time, or the clock may have been set.
     */
    constructor(
        readonly space: string,
        stored: ReadonlyMap<string, Json>,
        {
            unwatched = false,
            nonce = () => randomBytes(16).toString("hex"),
            absentMs = ABSENT_MS,
        } = {},
    ) {
        this.nonce = nonce;
        this.absentMs = absentMs;
        this.unwatched = unwatched;
        this.takeUp(stored);
    }

    private takeUp(stored: ReadonlyMap<string, Json>): void {
        [this.passed, this.wall] = one<[number, number]>(stored, "latest") ?? [0, 0];
        this.roster = Roster.read(all<Letter>(stored, "roster/").values());
        this.tips = all<Tip>(stored, "tip/");
        this.base = asPlaces(one<Letter>(stored, "base") ?? {});
        const covers = one<{ by: string; seq: number; upto: Letter }>(stored, "covers");
        this.covers = covers === null ? null : { ...covers, upto: asPlaces(covers.upto) };
        const have = [...all<Letter>(stored, "have/")];
        this.have = new Map(have.map(([mac, places]) => [mac, asPlaces(places)]));
        this.seen = all<number>(stored, "seen/");
        this.floor = one<Floor>(stored, "floor") ?? NOBODY;
        this.head = one<Head>(stored, "head");
        this.shares = all<Share>(stored, "share/");
        this.limits = all<Limit>(stored, "limit/");
    }

    /** The names of all records there may be about this link. */
    private *records(): Iterable<string> {
        yield* ["latest", "base", "covers", "floor", "head"];
        yield* this.roster.statements.map((_, before) => rosterKey(before + 1));
        for (const mac of this.have.keys()) {
            yield `have/${mac}`;
        }
        for (const mac of this.seen.keys()) {
            yield `seen/${mac}`;
        }
        for (const name of this.shares.keys()) {
            yield `share/${name}`;
        }
        for (const purse of this.limits.keys()) {
            yield `limit/${purse}`;
        }
        for (const [mac, [last]] of this.tips) {
            yield `tip/${mac}`;
            for (let seq = (this.base.get(mac) ?? 0) + 1; seq <= last; seq += 1) {
                yield entryKey(mac, seq);
            }
        }
    }

    // -- connections -------------------------------------------------------

    /** Greet a new connection. `audience` is the address the Mac dialled, as the host saw it. */
    connect(line: string, audience: string): Outcome {
        const nonce = this.nonce();
        this.lines.set(line, { nonce, audience, mac: null });
        const out = new Outcome();
        out.send.push([line, { op: "prove", v: PROTOCOL, nonce, audience }]);
        return out;
    }

    /** Take back a connection that outlived the relay object itself. */
    resume(line: string, [nonce, audience, mac]: Known): void {
        this.lines.set(line, { nonce, audience, mac });
    }

    /** What {@link resume} needs to know about a connection. */
    describe(line: string): Known | null {
        const known = this.lines.get(line);
        return known === undefined ? null : [known.nonce, known.audience, known.mac];
    }

    disconnect(line: string, now: number): Outcome {
        const out = new Outcome();
        const gone = this.lines.get(line);
        this.lines.delete(line);
        if (gone !== undefined && gone.mac !== null) {
            this.time(out, now);
            this.seen.set(gone.mac, now);
            out.keep.set(`seen/${gone.mac}`, now);
            this.tell(out, this.presence());
        }
        return out;
    }

    /** Handle one message at `now`, by the host's clock. Whatever it is, the relay stays sound. */
    receive(line: string, message: Json, now: number): Outcome {
        const known = this.lines.get(line);
        if (known === undefined) {
            return new Outcome();
        }
        const time = new Outcome();
        const passed = this.time(time, now);
        const out = new Outcome(time.keep);
        const said = isObject(message) ? maybe(message, "op") : null;
        const op = typeof said === "string" && OPS.has(said) ? said : null;
        try {
            if (op === null) {
                throw new Refused("unknown");
            }
            if (known.mac === null) {
                this.introduce(line, known, op, message, out, passed);
            } else {
                const handler = HANDLERS.get(op);
                if (handler === undefined) {
                    throw new Refused("already in");
                }
                this[handler](line, known.mac, message, out, passed);
            }
            return out;
        } catch (error) {
            if (error instanceof Refused) {
                return this.refuse(line, known, time, { to: op, why: error.why, ...error.more });
            }
            if (error instanceof Malformed) {
                return this.refuse(line, known, time, { to: op, why: "malformed" });
            }
            throw error;
        }
    }

    private refuse(line: string, known: Line, time: Outcome, answer: Letter): Outcome {
        const out = new Outcome(time.keep);
        out.send.push([line, { op: "refused", ...answer }]);
        if (known.mac === null) {
            // Whoever cannot say who they are gets one try per connection.
            this.lines.delete(line);
            out.close.push(line);
        }
        return out;
    }

    private introduce(
        line: string,
        known: Line,
        op: string,
        message: Json,
        out: Outcome,
        now: number,
    ): void {
        const proof = decode(field(message, "proof"));
        const token = count(field(message, "token"), MAX_TOKEN);
        let roster = this.roster;
        let mac: string;
        if (op === "found") {
            const founded = new Roster().after(field(message, "statement"));
            const [first] = founded.statements as readonly [Statement];
            mac = first.by;
            if (roster.statements.length === 0) {
                roster = founded;
            } else if (pack(roster.statements[0] as Json) !== pack(first)) {
                throw new Refused("taken");
            }
            // Otherwise the founder never heard the first welcome and asks again.
        } else if (op === "hello") {
            mac = id(field(message, "mac"));
        } else {
            throw new Refused("who are you");
        }
        const card = roster.cards.get(mac);
        if (card === undefined) {
            throw new Refused("not linked", { roster: roster.statements });
        }
        if (!card.signed("hello", greeting(this.space, known), proof)) {
            throw new Refused("not proven");
        }
        if (roster !== this.roster) {
            this.roster = roster;
            out.keep.set(rosterKey(1), roster.statements[0] as Json);
        }
        this.hangUpOn(mac, out);
        known.mac = mac;
        this.seen.set(mac, this.wall);
        out.keep.set(`seen/${mac}`, this.wall);
        this.mindTheToken(token, out, now);
        out.send.push([
            line,
            {
                op: "welcome",
                now: this.wall,
                tips: this.tips,
                base: this.base,
                roster: this.roster.statements,
                floor: this.floorView(now),
                head: this.freshHead(out, now),
                here: this.here(),
                seen: this.seen,
            },
        ]);
        this.tell(out, this.presence(), { but: line });
    }

    /** Learn from a Mac that remembers a later floor than the relay does. */
    private mindTheToken(seen: number, out: Outcome, now: number): void {
        if (seen > this.floor.token) {
            this.floor = { holder: UNKNOWN, token: seen, until: now + FLOOR_MS, touched: now };
            out.keep.set("floor", this.floor);
        }
    }

    // -- the logs ----------------------------------------------------------

    private append(line: string, mac: string, message: Json, out: Outcome): void {
        const raw = field(message, "entry");
        const entry = Entry.fromJson(raw);
        if (entry.mac !== mac || entry.space !== this.space) {
            throw new Refused("not yours");
        }
        if (entry.sealed.length > MAX_SEALED_BYTES) {
            throw new Refused("too large");
        }
        const [seq, digest] = this.tips.get(mac) ?? [0, NO_ENTRY];
        if (entry.seq === seq && entry.digest === digest) {
            out.send.push([line, { op: "kept", seq }]);
            return;
        }
        if (entry.seq !== seq + 1 || entry.previous !== digest) {
            throw new Refused("out of turn", { tip: [seq, digest] });
        }
        if (!entry.isSignedBy(this.roster.cards.get(mac) as Card)) {
            throw new Malformed("not signed by its author");
        }
        const tip: Tip = [entry.seq, entry.digest];
        this.tips.set(mac, tip);
        out.keep.set(entryKey(mac, entry.seq), raw);
        out.keep.set(`tip/${mac}`, tip);
        out.send.push([line, { op: "kept", seq: entry.seq }]);
        this.tell(out, { op: "entries", entries: [raw], more: false, n: null }, { but: line });
        if (entry.covers !== null) {
            this.noteCheckpoint(entry.mac, entry.seq, entry.covers, out);
        }
        this.noteHave(mac, new Map([...(this.have.get(mac) ?? []), [mac, entry.seq]]), out);
        this.tidy(out);
    }

    /** Remember the latest summary, unless its author had read too little. */
    private noteCheckpoint(by: string, seq: number, covered: Places, out: Outcome): void {
        const upto = new Map<string, number>();
        for (const [mac, last] of covered) {
            upto.set(mac, Math.min(last, this.tips.get(mac)?.[0] ?? 0));
        }
        if ([...this.base].every(([mac, base]) => (upto.get(mac) ?? 0) >= base)) {
            this.covers = { by, seq, upto };
            out.keep.set("covers", this.covers);
        }
    }

    private fetch(line: string, mac: string, message: Json, out: Outcome): void {
        const after = places(field(message, "after"));
        const n = count(field(message, "n"));
        this.noteHave(mac, after, out);
        const behind = [...this.base].some(
            ([name, base]) => this.tips.has(name) && (after.get(name) ?? 0) < base,
        );
        if (behind && this.covers !== null) {
            // Entries it needs are gone. The latest summary contains them.
            const { by, seq } = this.covers;
            out.send.push([line, { op: "start over", by, seq }]);
            out.pages.push({ line, after: new Map([[by, seq - 1]]), only: by, n: null });
        } else {
            out.pages.push({ line, after, only: null, n });
        }
        this.tidy(out);
    }

    /** A Mac says how far it has read, now that it holds a checkpoint. */
    private read(_line: string, mac: string, message: Json, out: Outcome): void {
        this.noteHave(mac, places(field(message, "upto")), out);
        this.tidy(out);
    }

    private noteHave(mac: string, have: Places, out: Outcome): void {
        const before = this.have.get(mac);
        const same =
            before !== undefined &&
            before.size === have.size &&
            [...have].every(([name, seq]) => before.get(name) === seq);
        if (!same) {
            this.have.set(mac, have);
            out.keep.set(`have/${mac}`, have);
        }
    }

    /** Drop entries a checkpoint contains, once nobody needs them singly. */
    private tidy(out: Outcome): void {
        if (this.covers === null) {
            return;
        }
        const { by, seq: at, upto } = this.covers;
        for (const mac of this.roster.cards.keys()) {
            const reads = this.online(mac) || this.wall - (this.seen.get(mac) ?? 0) < this.absentMs;
            if (reads && (this.have.get(mac)?.get(by) ?? 0) < at) {
                return;
            }
        }
        let changed = false;
        for (const [mac, last] of upto) {
            const keepFrom = mac === by ? Math.min(last, at - 1) : last;
            const base = this.base.get(mac) ?? 0;
            for (let seq = base + 1; seq <= keepFrom; seq += 1) {
                out.keep.set(entryKey(mac, seq), null);
                changed = true;
            }
            if (keepFrom > base) {
                this.base.set(mac, keepFrom);
            }
        }
        if (changed) {
            out.keep.set("base", new Map(this.base));
        }
    }

    // -- the floor ---------------------------------------------------------

    private askFloor(line: string, mac: string, message: Json, out: Outcome, now: number): void {
        const idle = count(field(message, "idle_ms"));
        const n = count(field(message, "n"));
        const touched = Math.max(0, now - idle);
        const { holder, token, until } = this.floor;
        if (holder === mac || holder === null || now >= until) {
            this.floor = {
                holder: mac,
                token: holder === mac ? token : token + 1,
                until: now + FLOOR_MS,
                touched: holder === mac ? Math.max(touched, this.floor.touched) : touched,
            };
            out.keep.set("floor", this.floor);
            if (holder !== mac) {
                this.tell(out, { op: "floor", ...this.floorView(now), n: null }, { but: line });
            }
        } else if (idle < ACTIVE_MS && touched > this.floor.touched + LEAD_MS) {
            this.tell(out, { op: "please yield", token }, { only: holder });
        }
        out.send.push([line, { op: "floor", ...this.floorView(now), n }]);
    }

    /** The holder steps back. Whoever wants the floor may now ask. */
    private yield(_line: string, mac: string, message: Json, out: Outcome, now: number): void {
        const { holder, token } = this.floor;
        if (holder !== mac || count(field(message, "token")) !== token) {
            return;
        }
        this.floor = { ...NOBODY, token };
        out.keep.set("floor", this.floor);
        this.tell(out, { op: "floor", ...this.floorView(now), n: null });
    }

    private floorView(now: number): Letter {
        const { holder, token, until } = this.floor;
        const live = holder !== null && now < until;
        return { holder: live ? holder : null, token, lasts_ms: live ? FLOOR_MS : 0 };
    }

    // -- where the person left off -----------------------------------------

    /** Keep the latest workspace. Only the current floor may write it. */
    private putHead(line: string, mac: string, message: Json, out: Outcome, now: number): void {
        const token = count(field(message, "token"));
        const epoch = count(field(message, "epoch"));
        if (field(message, "box") === null) {
            // Its own offer, or that of a Mac that may be away for good when everything is erased.
            const whose = id(field(message, "mac"));
            if (this.head?.mac === whose) {
                this.dropHead(out);
                const gone = { mac: whose, token, epoch, box: null, sig: null, at: now };
                this.tell(out, { op: "head", ...gone }, { but: line });
            }
            return;
        }
        const box = word(field(message, "box"), MAX_HEAD_CHARS);
        const sig = word(field(message, "sig"), MAX_WORD_CHARS);
        if (this.floor.holder !== mac || token !== this.floor.token) {
            throw new Refused("stale", { token: this.floor.token });
        }
        this.head = { mac, token, epoch, box, sig, at: now };
        out.keep.set("head", this.head);
        this.tell(out, { op: "head", ...this.head }, { but: line });
    }

    private freshHead(out: Outcome, now: number): Head | null {
        if (this.head !== null && now - this.head.at >= HEAD_MS) {
            this.dropHead(out);
        }
        return this.head;
    }

    private dropHead(out: Outcome): void {
        this.head = null;
        out.keep.set("head", null);
    }

    // -- shares of a limit -------------------------------------------------

    /** Hand out part of a limit so that the parts never exceed the whole. */
    private askShare(line: string, mac: string, message: Json, out: Outcome, now: number): void {
        const purse = id(field(message, "purse"));
        const window = count(field(message, "window_ms"), MAX_WINDOW_MS);
        const hold = count(field(message, "hold_ms"), MAX_HOLD_MS);
        const want = count(field(message, "want"));
        const limit = count(field(message, "limit"));
        const n = count(field(message, "n"));
        const since = Stamp.fromJson(field(message, "since"));
        const used = field(message, "used");
        if (!isList(used) || used.length > MAX_USED || window === 0) {
            throw new Refused("malformed");
        }
        const tail = used.map(pair).map(([units, age]) => [units, now - age + window] as const);
        const key = `${purse}/${mac}`;
        const mine = this.shares.get(key);
        if (n <= (mine?.n ?? 0)) {
            throw new Refused("old", { purse, n: mine?.n ?? 0 });
        }
        const whole = this.wholeOf(purse, limit, since, out);
        let taken = 0;
        for (const [name, other] of [...this.shares]) {
            if (name === key || !name.startsWith(`${purse}/`)) {
                continue;
            }
            taken += committed(other, now);
            if (committed(other, now) === 0 && !this.roster.cards.has(macOf(name))) {
                // It left, and what it was still allowed is over as well.
                this.shares.delete(name);
                out.keep.set(`share/${name}`, null);
            }
        }
        const held = mine !== undefined && now < mine.until ? mine.units : 0;
        const free = Math.max(0, whole - taken);
        const share: Share = {
            units: want <= held ? want : Math.max(held, Math.min(want, free)),
            until: now + hold,
            window,
            tail: tail.filter(([, end]) => end > now),
            n,
        };
        this.shares.set(key, share);
        out.keep.set(`share/${key}`, share);
        out.send.push([line, { op: "share", purse, units: share.units, hold_ms: hold, n }]);
    }

    /** The Macs may disagree about a limit for a while. The one written last counts. */
    private wholeOf(purse: string, limit: number, since: Stamp, out: Outcome): number {
        const latest = this.limits.get(purse);
        if (latest !== undefined && !since.isAfter(Stamp.fromJson(latest[1]))) {
            return latest[0];
        }
        const written: Limit = [limit, since.toJson()];
        this.limits.set(purse, written);
        out.keep.set(`limit/${purse}`, written);
        return limit;
    }

    // -- who belongs -------------------------------------------------------

    /** Add a statement about who belongs. */
    private changeRoster(_line: string, mac: string, message: Json, out: Outcome): void {
        const statement = field(message, "statement");
        const roster = this.roster.after(statement);
        const n = roster.statements.length;
        if (field(statement, "by") !== mac) {
            throw new Refused("not yours");
        }
        const gone = maybe(statement, "removes") as string | null;
        const tip = this.tips.get(gone ?? "") ?? [0, NO_ENTRY];
        if (gone !== null && pack(field(statement, "last")) !== pack(tip)) {
            throw new Refused("out of turn", { n, tip });
        }
        this.roster = roster;
        out.keep.set(rosterKey(n), statement);
        // The one that leaves hears it too, signed, before its line closes.
        this.tell(out, { op: "roster", statement });
        if (gone !== null) {
            this.sayGoodbye(gone, out);
            this.tidy(out);
        }
    }

    /** A Mac was shut out. What it was granted counts until it ends by itself. */
    private sayGoodbye(gone: string, out: Outcome): void {
        this.hangUpOn(gone, out);
        if (this.floor.holder === gone) {
            this.floor = { ...this.floor, holder: UNKNOWN };
            out.keep.set("floor", this.floor);
        }
        if (this.head?.mac === gone) {
            this.dropHead(out);
        }
        if (this.have.delete(gone)) {
            out.keep.set(`have/${gone}`, null);
        }
        if (this.seen.delete(gone)) {
            out.keep.set(`seen/${gone}`, null);
        }
    }

    /** The last Mac leaves and takes everything with it. */
    private end(line: string, mac: string, _message: Json, out: Outcome): void {
        const { cards } = this.roster;
        if (cards.size !== 1 || !cards.has(mac)) {
            throw new Refused("not alone");
        }
        for (const name of this.records()) {
            out.keep.set(name, null);
        }
        out.send.push([line, { op: "ended" }]);
        out.close.push(line);
        this.lines.delete(line);
        this.takeUp(new Map());
    }

    // -- small things ------------------------------------------------------

    /**
     * How much time has passed, as far as anybody can tell. Everything granted is
     * measured in this. A step over a new start of the host counts as nothing.
     */
    private time(out: Outcome, wall: number): number {
        const [passed, before] = [this.passed, this.wall];
        if (this.passed === 0) {
            this.passed = wall;
        } else if (!this.unwatched) {
            this.passed += Math.max(0, wall - this.wall);
        }
        [this.wall, this.unwatched] = [wall, false];
        if (this.passed !== passed || wall !== before) {
            out.keep.set("latest", [this.passed, wall]);
        }
        return this.passed;
    }

    private online(mac: string): boolean {
        return [...this.lines.values()].some((line) => line.mac === mac);
    }

    private here(): string[] {
        const macs = new Set([...this.lines.values()].map((line) => line.mac));
        return [...macs].filter((mac) => mac !== null).sort();
    }

    private presence(): Letter {
        return { op: "presence", here: this.here(), seen: this.seen };
    }

    private hangUpOn(mac: string, out: Outcome): void {
        for (const [line, known] of [...this.lines]) {
            if (known.mac === mac) {
                this.lines.delete(line);
                out.close.push(line);
            }
        }
    }

    private tell(out: Outcome, letter: Letter, to: { but?: string; only?: string } = {}): void {
        for (const [line, known] of this.lines) {
            const meant = to.only === undefined || known.mac === to.only;
            if (known.mac !== null && line !== to.but && meant) {
                out.send.push([line, letter]);
            }
        }
    }
}

type Handler =
    | "append"
    | "fetch"
    | "read"
    | "askFloor"
    | "yield"
    | "putHead"
    | "askShare"
    | "changeRoster"
    | "end";

const HANDLERS: ReadonlyMap<string, Handler> = new Map([
    ["append", "append"],
    ["fetch", "fetch"],
    ["read", "read"],
    ["floor", "askFloor"],
    ["yield", "yield"],
    ["head", "putHead"],
    ["share", "askShare"],
    ["roster", "changeRoster"],
    ["end", "end"],
]);

const OPS: ReadonlySet<string> = new Set(["found", "hello", ...HANDLERS.keys()]);

/** The most this share can still account for in any window ending now or later. */
function committed(share: Share, now: number): number {
    const live = now < share.until + share.window ? share.units : 0;
    let spent = 0;
    for (const [units, end] of share.tail) {
        spent += end > now ? units : 0;
    }
    return Math.max(live, spent);
}

// -- pages ------------------------------------------------------------------

/**
 * Write one letter from stored entries, each in the form {@link pack} gave it.
 *
 * It ends at {@link PAGE_CHARS} but holds at least one entry, however long.
 * `null` if there is no entry, and no question `n` that waits for an answer.
 */
export function cutPage(entries: Iterable<string>, n: number | null = null): string | null {
    const taken: string[] = [];
    let chars = 0;
    let more = false;
    for (const entry of entries) {
        chars += entry.length;
        if (taken.length > 0 && chars > PAGE_CHARS) {
            more = true;
            break;
        }
        taken.push(entry);
    }
    if (taken.length === 0 && n === null) {
        return null;
    }
    return `{"entries":[${taken.join(",")}],"more":${more},"n":${n},"op":"entries"}`;
}

/** What a Mac signs to prove who it is, to this relay, this once. */
function greeting(space: string, { nonce, audience }: Line): Buffer {
    return canonical({ space, nonce, audience });
}

// -- reading what arrives -----------------------------------------------------

function word(value: Json, most: number): string {
    if (typeof value !== "string" || value === "" || length(value) > most) {
        throw new Refused("malformed");
    }
    return value;
}

function id(value: Json): string {
    if (!isId(value)) {
        throw new Refused("malformed");
    }
    return value;
}

function count(value: Json, most?: number): number {
    if (!isWhole(value, most)) {
        throw new Refused("malformed");
    }
    return value;
}

function pair(value: Json): readonly [number, number] {
    if (!isList(value) || value.length !== 2) {
        throw new Refused("malformed");
    }
    return [count(value[0] as Json), count(value[1] as Json)];
}

function places(value: Json): Places {
    if (!isObject(value) || Object.keys(value).length > MAX_PLACES) {
        throw new Refused("malformed");
    }
    return new Map(Object.entries(value).map(([mac, seq]) => [id(mac), count(seq)]));
}

// -- reading what was stored --------------------------------------------------

/** One record, or `null`. This module wrote it itself, so its shape is known. */
function one<T extends Json>(stored: ReadonlyMap<string, Json>, key: string): T | null {
    return (stored.get(key) ?? null) as T | null;
}

/** Everything filed under a prefix, by the rest of its key and in that order. */
function all<T extends Json>(stored: ReadonlyMap<string, Json>, prefix: string): Map<string, T> {
    const keys = [...stored.keys()].filter((key) => key.startsWith(prefix)).sort();
    return new Map(keys.map((key) => [key.slice(prefix.length), stored.get(key) as T]));
}

function asPlaces(value: Letter): Map<string, number> {
    return new Map(Object.entries(value) as [string, number][]);
}

function rosterKey(place: number): string {
    return `roster/${String(place).padStart(4, "0")}`;
}

export function entryKey(mac: string, seq: number): string {
    return `entry/${mac}/${String(seq).padStart(10, "0")}`;
}

/** Shares are filed by purse, then by Mac. */
function macOf(share: string): string {
    return share.split("/")[1] as string;
}
