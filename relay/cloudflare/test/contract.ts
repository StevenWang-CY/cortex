/** Reading `contracts/link/relay.json`, and leading a relay through its stories. */

import text from "../../../contracts/link/relay.json?raw";
import { sha256 } from "../src/envelope";
import type * as meeting from "../src/meeting";
import type * as relay from "../src/relay";
import type { Known, Outcome, Page, Relay } from "../src/relay";
import type * as wire from "../src/wire";
import { isList, isObject, type Json, type Letter, pack } from "../src/wire";

const SPACE = "5".repeat(32);

/** What is being tested. `bugs.test.ts` passes copies with a mistake in them. */
export type Port = Pick<typeof relay, "Relay" | "cutPage"> &
    Pick<typeof meeting, "Meeting"> &
    Pick<typeof wire, "Malformed" | "pack" | "unpack">;

export type Story = {
    readonly story: { readonly name: string; readonly absent_ms: number; readonly stored: Letter };
    readonly steps: readonly Step[];
};

type Step =
    | { readonly do: "restart" }
    | (Told & { readonly do: "connect"; readonly audience: string; readonly nonce: string })
    | (Told & { readonly do: "say"; readonly now: number; readonly letter: Letter })
    | (Told & { readonly do: "hang up"; readonly now: number });

type Told = {
    readonly line: string;
    readonly gives: Json;
    /** A hash of all records after this step. */
    readonly records: string;
    /** A hash of the letter each page becomes. */
    readonly letters?: readonly (string | null)[];
};

type MeetingStep = { readonly line: string; readonly gives: Json } & (
    | { readonly do: "join"; readonly as: meeting.Role; readonly now: number }
    | { readonly do: "letter"; readonly letter: Json }
    | { readonly do: "leave" }
);

export type Contract = {
    readonly limits: { readonly [module: string]: { readonly [name: string]: Json } };
    readonly door: { readonly sentence: string; readonly visits_a_minute: number };
    readonly wire: readonly { readonly text: string; readonly reads: boolean }[];
    readonly meeting: readonly MeetingStep[];
    readonly relay: readonly Story[];
};

/** Undo the shortening of repetitions: `{"~": ["before", ["ab", 1000], "after"]}`. */
function expand(value: Json): Json {
    if (isList(value)) {
        return value.map(expand);
    }
    if (!isObject(value)) {
        return value;
    }
    const parts = Object.hasOwn(value, "~") ? value["~"] : undefined;
    if (isList(parts)) {
        return parts
            .map((part) => (isList(part) ? String(part[0]).repeat(Number(part[1])) : String(part)))
            .join("");
    }
    // Not by assignment, which would take a field named __proto__ for something else.
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, expand(item)]));
}

export const contract = expand(JSON.parse(text) as Json) as unknown as Contract;

/** Where a story keeps its records. */
export type Shelf = {
    load(): ReadonlyMap<string, Json>;
    keep(records: ReadonlyMap<string, Json>): void;
    page(page: Page): string | null;
    /** Every record as text, in the order of the keys. */
    all(): Iterable<readonly [key: string, text: string]>;
};

/** Records in memory, but as text, so that nothing is shared with a relay by accident. */
export class Memory implements Shelf {
    private readonly records = new Map<string, string>();

    constructor(private readonly port: Port) {}

    load(): ReadonlyMap<string, Json> {
        return new Map([...this.records].map(([key, text]) => [key, JSON.parse(text) as Json]));
    }

    keep(records: ReadonlyMap<string, Json>): void {
        for (const [key, value] of records) {
            if (value === null) {
                this.records.delete(key);
            } else {
                this.records.set(key, this.port.pack(value));
            }
        }
    }

    all(): Iterable<readonly [string, string]> {
        return [...this.records].sort(([one], [other]) => (one < other ? -1 : 1));
    }

    page({ after, only, n }: Page): string | null {
        const entries = [...this.all()].filter(([key]) => {
            const [kind, mac = "", seq] = key.split("/");
            const wanted = only === null || only === mac;
            return kind === "entry" && wanted && Number(seq) > (after.get(mac) ?? 0);
        });
        return this.port.cutPage(entries.map(([, text]) => text), n);
    }
}

/**
 * One relay on its way through a story, step by step.
 *
 * With `rebuilt` it is thrown away before every step and built again from its
 * records and from what it said about its connections, as a host may do any time.
 */
export class Telling {
    private readonly steps: Step[];
    private relay: Relay | null = null;
    private lines: string[] = [];
    private nonce = "";
    /** Whether the host has heard anything since it started. */
    private watched = false;
    private place = -1;

    constructor(
        private readonly told: Story,
        private readonly port: Port,
        private readonly rebuilt = false,
    ) {
        this.steps = [...told.steps];
    }

    get over(): boolean {
        return this.steps.length === 0;
    }

    /** Take the next step. Returns what is different from the contract, or `null`. */
    next(shelf: Shelf): string | null {
        const step = this.steps.shift();
        this.place += 1;
        if (this.place === 0) {
            shelf.keep(new Map(Object.entries(this.told.story.stored)));
        }
        if (step === undefined || step.do === "restart") {
            [this.relay, this.lines, this.watched] = [null, [], false];
            return null;
        }
        const relay = this.awake(shelf);
        const outcome = this.take(step, relay);
        const gives = this.port.pack(answer(outcome));
        shelf.keep(outcome.keep);
        const records = [...shelf.all()].map(([key, text]) => `${JSON.stringify(key)}:${text}`);
        const letters = outcome.pages.map((page) => shelf.page(page));
        const got = [gives, shortHash(`{${records.join(",")}}`), ...letters.map(shortHash)];
        const right = [pack(step.gives), step.records, ...(step.letters ?? [])];
        const wrong = got.findIndex((part, index) => part !== right[index]);
        if (wrong < 0 && got.length === right.length) {
            return null;
        }
        return [
            `${this.told.story.name}, step ${this.place}: ${pack(step).slice(0, 300)}`,
            `expected ${String(right[wrong]).slice(0, 600)}`,
            `got      ${String(got[wrong]).slice(0, 600)}`,
        ].join("\n");
    }

    private take(step: Exclude<Step, { do: "restart" }>, relay: Relay): Outcome {
        switch (step.do) {
            case "connect":
                this.nonce = step.nonce;
                this.lines.push(step.line);
                return relay.connect(step.line, step.audience);
            case "say":
                this.watched ||= relay.describe(step.line) !== null;
                return relay.receive(
                    step.line,
                    this.port.unpack(this.port.pack(step.letter)),
                    step.now,
                );
            case "hang up":
                return relay.disconnect(step.line, step.now);
        }
    }

    private awake(shelf: Shelf): Relay {
        if (this.relay !== null && !this.rebuilt) {
            return this.relay;
        }
        const before = this.relay;
        const known = this.lines.map((line): [string, Known | null] => [
            line,
            before?.describe(line) ?? null,
        ]);
        this.relay = new this.port.Relay(SPACE, shelf.load(), {
            nonce: () => this.nonce,
            absentMs: this.told.story.absent_ms,
            ...(!this.watched && { unwatched: true }),
        });
        for (const [line, what] of known) {
            if (what !== null) {
                this.relay.resume(line, what);
            }
        }
        return this.relay;
    }
}

/** An outcome in the form the contract has it: empty parts are left out. */
function answer({ keep, send, pages, close }: Outcome): Json {
    return {
        ...(keep.size > 0 && { keep }),
        ...(send.length > 0 && { send }),
        ...(pages.length > 0 && { pages }),
        ...(close.length > 0 && { close }),
    };
}

function shortHash(text: string | null): string | null {
    return text === null ? null : sha256(text).toString("hex").slice(0, 16);
}

/** Tell a whole story in memory. Returns the first difference, or `null`. */
export function tell(told: Story, port: Port, rebuilt = false): string | null {
    const telling = new Telling(told, port, rebuilt);
    const shelf = new Memory(port);
    while (!telling.over) {
        const wrong = telling.next(shelf);
        if (wrong !== null) {
            return wrong;
        }
    }
    return null;
}

/** The frames that the port reads although it should not, or the other way round. */
export function misread(port: Port): string[] {
    const reads = (text: string): boolean => {
        try {
            port.unpack(text);
            return true;
        } catch (error) {
            if (error instanceof port.Malformed) {
                return false;
            }
            throw error;
        }
    };
    return contract.wire
        .filter((frame) => reads(frame.text) !== frame.reads)
        .map(({ text }) => text.slice(0, 80));
}

/** The first step of the recorded meeting that goes differently, or `null`. */
export function misled(port: Port): string | null {
    let meeting: InstanceType<Port["Meeting"]> | null = null;
    for (const [place, step] of contract.meeting.entries()) {
        let gives: Json = null;
        if (step.do === "join") {
            meeting ??= new port.Meeting(step.now);
            gives = meeting.join(step.line, step.as, step.now);
        } else if (step.do === "letter") {
            gives = meeting?.passOn(step.line, step.letter) ?? null;
        } else {
            meeting?.leave(step.line);
        }
        if (pack(gives) !== pack(step.gives)) {
            return `step ${place}: expected ${pack(step.gives)}, got ${pack(gives)}`;
        }
    }
    return null;
}
