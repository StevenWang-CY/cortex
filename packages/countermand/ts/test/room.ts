/** A room, somebody who puts things into it on request, and a memory that outlives them. */
import { after, type Change, Journal, type Kept, NOTHING_KEPT, type Permission } from "@countermand/journal";
import { type Do, type Effects, Participant, type Refused, type Report, type Step, type Undo } from "@countermand/participant";

export const END = 1_000;

export function step(name = "lamp", { grant = "grant-1", ends = END } = {}): Step<string> {
    return { step: name, grant, digest: "digest-1", ends, act: name };
}

/** Nobody asks for a change any more this long after its permission has ended. */
export const LETS_GO = 1_000_000;

export function doing(steps: Step<string>[] = [step()], { by = "A", at = 1 } = {}): Do<string> {
    return { place: { epoch: by, at }, revision: 1, letGoAfter: LETS_GO, steps };
}

export function undoing(steps: Permission[] = [step()], { id = "undo-1", asked = true, since = 0, by = "A", at = 2 } = {}): Undo {
    return { id, why: asked ? "asked" : "tidying up", asked, since, place: { epoch: by, at }, steps };
}

export interface Said {
    readonly to: string;
    readonly step: string;
    readonly number: number;
    readonly says: string;
    readonly code: string;
    readonly detail: string;
    /** When work on it began, or null if it follows from the command alone. */
    readonly since: number | null;
}

/** `things` and `kept` survive a death. Nothing else does. */
export class Room {
    readonly things = new Map<string, "as made" | "changed" | "in use">();
    /** By its label a thing is known until somebody has written down what it is. */
    readonly labels = new Set<string>();
    kept: Kept;
    made = 0;
    wall = 0;
    full = false;
    closed: Refused | null = null;
    /** What goes wrong, and where. */
    readonly fails = new Map<string, Error>();
    /** What somebody else does at a point in the middle of it all. */
    readonly during = new Map<string, () => void>();
    /** What the participant can do to the room. A test may put something else in its place. */
    readonly effects: Effects<string> = this.hands();
    visited: string[] = [];
    sent: Said[] = [];
    readonly troubles: string[] = [];
    journal: Journal;
    participant: Participant<string>;
    private fatal = 0;
    private died: () => void = () => undefined;

    constructor(kept: Partial<Kept> = {}) {
        this.kept = { ...NOTHING_KEPT, epoch: "A", ...kept };
        [this.journal, this.participant] = this.start();
    }

    /** Start again from what survived. */
    wake(): void {
        [this.journal, this.participant] = this.start();
    }

    private start(): [Journal, Participant<string>] {
        const journal = new Journal(this.kept, (change) => this.write(change));
        return [journal, new Participant(journal, this.effects, {
            clock: () => ({ wall: this.wall, mono: 0 }),
            gate: () => this.closed,
            word: async (report) => wordOf(report),
            send: (body) => { this.send(body as unknown as Said); },
            trouble: (error) => { this.troubles.push(error instanceof Error ? error.message : String(error)); },
        })];
    }

    /** Do it, but die at the point with this number. Then start again and say hello. Returns whether it lived. */
    async live(work: () => Promise<void>, fatal: number): Promise<boolean> {
        this.visited = [];
        this.fatal = fatal;
        const death = new Promise<"died">((resolve) => { this.died = () => { resolve("died"); }; });
        const end = await Promise.race([work(), death]);
        this.fatal = 0;
        if (end !== "died") return true;
        this.wake();
        await this.participant.connected("A");
        return false;
    }

    /** Everything that was said since the last time. */
    says(): string[] {
        const said = this.sent.map((body) => body.says);
        this.sent = [];
        return said;
    }

    phase(name = "lamp"): string | undefined { return this.journal.get(name)?.phase; }

    private async at(where: string): Promise<void> {
        this.visited.push(where);
        if (this.visited.length === this.fatal) {
            // A dead process does not raise anything. It is just not heard of again.
            this.died();
            await new Promise(() => undefined);
        }
        this.meanwhile(where);
    }

    private meanwhile(where: string): void {
        const act = this.during.get(where);
        this.during.delete(where);
        act?.();
        const error = this.fails.get(where);
        if (error) throw error;
    }

    private async write(change: Change): Promise<void> {
        await this.at("write");
        if (this.full) throw new Error("disk full");
        this.kept = after(this.kept, change);
        await this.at("written");
    }

    private send(body: Said): void {
        this.meanwhile("send");
        this.sent.push(body);
    }

    private hands(): Effects<string> {
        return {
            prepare: async (act) => {
                await this.at("prepare");
                return { kind: "ready", inverse: { mark: `${act} ${this.made}` } };
            },
            make: async (_act, inverse, amend) => {
                await this.at("make");
                this.things.set(String(inverse.mark), "as made");
                this.labels.add(String(inverse.mark));
                this.made += 1;
                await this.at("made");
                await amend({ ...inverse, seen: true });
                return { kind: "made", detail: "It is there", seen: inverse.mark ?? null };
            },
            find: async (inverse) => {
                await this.at("find");
                const known = inverse.seen === true ? this.things : this.labels;
                return known.has(String(inverse.mark)) ? { kind: "standing", inverse: { ...inverse, seen: true } } : { kind: "absent" };
            },
            undo: async (inverse, asked) => {
                await this.at("take back");
                const mark = String(inverse.mark), state = this.things.get(mark);
                if (!state) return { kind: "gone", detail: "Somebody took it away", seen: null };
                if (state === "changed" || (state === "in use" && !asked)) {
                    return { kind: "left", detail: "It is somebody else's", seen: null };
                }
                this.things.delete(mark);
                await this.at("taken back");
                return { kind: "undone", detail: "It is gone", seen: null };
            },
        };
    }
}

function wordOf({ to, step: { step: name }, outcome, number, since }: Report): { [key: string]: string | number | null } {
    const code = "code" in outcome ? outcome.code : "";
    return { to, step: name, number, says: outcome.kind, code, detail: outcome.detail, since: since && since.wall };
}
