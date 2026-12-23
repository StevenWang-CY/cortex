/** A surface made of nothing but memory: a screen, a store, a clock, and a participant that can die. */
import { after, type Change, type Inverse, Journal, type Kept, NOTHING_KEPT, readKept } from "@countermand/journal";
import {
    type Do, type Effects, type Host, type Moment, Participant, type Refused, type Report, sameMoment, type Undo,
} from "@countermand/participant";
import type { ManifestAction } from "@shared/generated/cortex_schemas";
import { LONGEST_PERMISSION_MS, type Self, suggestionOf } from "@shared/wire/manifest";
import { batchOf, confirmed, readDo, readUndo, released, wordReceipt } from "@shared/wire/receipts";
import type { Death, Deed, Frame, Point, Receipt, Stories, Subject } from "./vector-runner";

/** Something Cortex put on the screen: a tab behind, or a file in front. */
interface Thing {
    readonly mark: string;
    readonly shownAt: number;
    read: boolean;
    changed: boolean;
}

export class Stage implements Subject {
    /** What survives a death, as a store would hold it. */
    private stored: unknown = undefined;
    private kept: Kept = NOTHING_KEPT;
    private readonly screen: Thing[] = [];
    private readonly sent: Receipt[] = [];
    private readonly self: Self;
    private participant: Participant<ManifestAction>;
    private memory: Journal;
    private died = signal();
    private dying: Death | null = null;
    private marks = 0;
    private wall: number;
    private allowed = true;
    private oldestConsent = 0;
    private failures = 0;

    constructor(private readonly stories: Stories) {
        this.wall = stories.wall;
        this.self = { executor: stories.surface, boot: stories.coordinators.B ?? "", instance: stories.instance };
        [this.memory, this.participant] = this.start();
    }

    private start(): [Journal, Participant<ManifestAction>] {
        this.kept = readKept(this.stored, this.wall, LONGEST_PERMISSION_MS);
        const journal = new Journal(this.kept, (change) => this.keep(change));
        return [journal, new Participant(journal, this.effects(), this.host())];
    }

    // -- the moves ---------------------------------------------------------------

    async connect(coordinator: string): Promise<void> {
        await this.survive(this.participant.connected(coordinator));
    }

    async restart(coordinator: string): Promise<void> {
        this.died = signal();
        [this.memory, this.participant] = this.start();
        await this.connect(coordinator);
    }

    async deliver({ type, payload }: Frame): Promise<void> {
        const { memory, participant } = this;
        if (type === "INTERVENTION_APPLY") {
            const command = await readDo(payload, this.self, this.wall).catch(() => null);
            if (command) await this.survive(participant.do(command));
        } else if (type === "INTERVENTION_RESTORE") {
            const command = attempt(() => readUndo(payload, this.self));
            if (command) await this.survive(participant.undo(command));
        } else if (type === "FORGET_EVERYTHING") {
            await this.survive(participant.forget());
        } else {
            await this.survive(participant.heard(confirmed(payload, memory.all())));
            await this.survive(participant.release(released(payload, memory.all())));
        }
    }

    die(at: Death): void { this.dying = at; }
    wait(milliseconds: number): void { this.wall += milliseconds; }
    allow(yes: boolean): void { this.allowed = yes; }
    consent(revision: number): void { this.oldestConsent = revision; }
    obstacles(count: number): void { this.failures = count; }
    damage(): void { this.stored = { entries: "unreadable" }; }

    person(does: Deed): void {
        if (does === "closes it") this.screen.length = 0;
        for (const thing of this.screen) {
            thing.read = true;
            thing.changed ||= does === "makes it their own";
        }
    }

    receipts(): readonly Receipt[] { return this.sent; }
    standing(): number { return this.screen.length; }
    made(): number { return this.marks; }
    untouched(): boolean { return true; }
    journal(): Record<string, string> {
        return Object.fromEntries(this.kept.entries.map((entry) => [entry.step, entry.phase]));
    }

    // -- dying -------------------------------------------------------------------

    /** Wait for the work, or for the death in the middle of it. */
    private async survive(work: Promise<void>): Promise<void> {
        await Promise.race([work, this.died.promise]);
    }

    private async point(when: keyof Death, point: Point | null): Promise<void> {
        if (point === null || this.dying?.[when] !== point) return;
        this.dying = null;
        this.died.give();
        await new Promise(() => undefined);
    }

    private async keep(change: Change): Promise<void> {
        const phase = change.put?.phase;
        const point = phase === "begun" ? "begin" : phase === "done" ? "finish" : phase ? "close" : null;
        await this.point("before", point);
        this.kept = after(this.kept, change);
        this.stored = JSON.parse(JSON.stringify(this.kept));
        await this.point("after", point);
    }

    // -- what a participant needs --------------------------------------------------

    private effects(): Effects<ManifestAction> {
        // An editor has one file in sight, and whoever stays there uses it. A page opens behind what
        // somebody is doing, and they use it once they have looked at it.
        const isInUse = (thing: Thing): boolean => (this.stories.surface === "browser" ? thing.read
            : thing === this.screen.at(-1) && (thing.read || !sameMoment(thing.shownAt, this.wall)));
        const thingOf = (inverse: Inverse): Thing | undefined => this.screen.find((thing) => thing.mark === inverse.mark);
        return {
            prepare: async (act) => ({ kind: "ready", inverse: { mark: `${suggestionOf(act).action_id} ${this.marks}` } }),
            make: async (_act, inverse, amend) => {
                this.marks += 1;
                this.screen.push({ mark: String(inverse.mark), shownAt: this.wall, read: false, changed: false });
                await this.point("after", "make");
                await amend({ ...inverse, found: true });
                return { kind: "made", detail: "Opened", seen: { mark: inverse.mark ?? null } };
            },
            find: async (inverse) => (thingOf(inverse) ? { kind: "standing", inverse } : { kind: "absent" }),
            undo: async (inverse, asked) => {
                const thing = thingOf(inverse);
                if (!thing) return { kind: "gone", detail: "It was closed already", seen: null };
                if (thing.changed || (isInUse(thing) && !asked)) return { kind: "left", detail: "It is in use", seen: null };
                if (this.failures > 0) {
                    this.failures -= 1;
                    return { kind: "stuck", code: "busy", detail: "It did not close" };
                }
                this.screen.splice(this.screen.indexOf(thing), 1);
                await this.point("after", "undo");
                return { kind: "undone", detail: "Closed again", seen: null };
            },
        };
    }

    private host(): Host<ManifestAction> {
        return {
            clock: () => this.now(),
            gate: ({ revision }: Do<ManifestAction>): Refused | null => {
                if (!this.allowed) return { kind: "refused", code: "execution_mode_denied", detail: "Only suggestions are allowed here" };
                if (revision < this.oldestConsent) return { kind: "refused", code: "consent_withdrawn", detail: "Consent changed since" };
                return null;
            },
            word: (report: Report) => wordReceipt(report, this.self, () => this.now(), () => crypto.randomUUID()),
            send: (body) => { this.sent.push(...batchOf(body).receipts as unknown as Receipt[]); },
            trouble: (error) => { throw error; },
        };
    }

    private now(): Moment { return { wall: this.wall, mono: 0 }; }
}

function signal(): { readonly promise: Promise<void>; readonly give: () => void } {
    let give = (): void => undefined;
    const promise = new Promise<void>((resolve) => { give = resolve; });
    return { promise, give };
}

function attempt(read: () => Undo): Undo | null {
    try {
        return read();
    } catch {
        return null;
    }
}
