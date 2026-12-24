/**
 * What this browser does because somebody agreed to it: `countermand`, joined to
 * the connection, to Chrome's tabs and to a journal in its storage. Whoever wants
 * something changed here, or changed back, goes through this.
 *
 * Commands wait in one line from the moment they arrive. Checking one takes
 * longer than checking another, so if the line began behind the checks, an undo
 * could overtake the change it is about. What Cortex allows does not wait: a "no"
 * counts at once.
 */
import type { ManifestAction } from "@shared/generated/cortex_schemas";
import type { Payload, Said } from "@shared/wire/envelope";
import { type Span, wasAgreedIn } from "@shared/wire/forget";
import type { Self } from "@shared/wire/manifest";
import { batchOf, confirmed, readDo, readUndo, released, turnedDown, wordReceipt } from "@shared/wire/receipts";
import { Journal } from "@countermand/journal";
import { type Moment, Participant } from "@countermand/participant";
import { once } from "../once";
import { Turns } from "../turns";
import { Allowed } from "./allowed";
import type { Undoing } from "./closing";
import type { Step } from "./opened";
import { thisRun } from "./run";
import { Store } from "./store";
import { after, tabEffects } from "./tabs";

interface Ports {
    /** Send, or let it be: the journal repeats what was not heard. */
    readonly say: (type: Said, payload: object) => boolean;
    /** This installation's name. */
    readonly instance: () => Promise<string>;
    /** This tab was opened for somebody, and is about to be sent to the page they agreed to. */
    readonly opening: (tab: number) => void;
}

interface Begun {
    readonly self: Self;
    readonly journal: Journal;
    readonly participant: Participant<ManifestAction>;
}

export class BrowserParticipant {
    private readonly allowed = new Allowed();
    private readonly turns = new Turns("a command was not taken");
    private readonly begun = once(() => this.begin());
    private readonly run = once(thisRun);
    private readonly boot = crypto.randomUUID();
    /** Names the Cortex process that speaks. */
    private epoch = "";
    /** The undo at hand. There is one at a time, because commands wait in line. */
    private undoing: Undoing = { id: "", again: () => undefined };

    constructor(private readonly ports: Ports) {}

    // -- what Cortex says --------------------------------------------------------

    /** Cortex can hear us, and `epoch` names its process. Only its permissions count from now on. */
    connected(epoch: string): Promise<void> {
        this.epoch = epoch;
        return this.next(({ participant }) => participant.connected(epoch));
    }

    /** Whether Cortex may change anything here, and since when the consent to it counts. */
    settings(payload: Payload): Promise<void> {
        return this.allowed.say(payload, this.epoch).catch((error: unknown) => { console.warn("[cortex] what is allowed could not be written down:", String(error)); });
    }

    do(payload: Payload): Promise<void> {
        return this.next(async ({ self, participant }) => participant.do(await readDo(payload, self)));
    }

    undo(payload: Payload): Promise<void> {
        return this.next(({ self, participant }) => {
            const command = readUndo(payload, self);
            this.undoing = { id: command.id, again: () => { void this.undo(payload); } };
            return participant.undo(command);
        });
    }

    /** What became of a suggestion: which of our reports arrived, and what is kept for good. */
    state(payload: Payload): Promise<void> {
        return this.next(async ({ journal, participant }) => {
            const heard = confirmed(payload, journal.all());
            if (heard.length > 0) await participant.heard(heard);
            const kept = released(payload, journal.all());
            if (kept.length > 0) await participant.release(kept);
        });
    }

    /** Receipts Cortex has no use for. If it says so for good, they need not be repeated. */
    rejected(payload: Payload): Promise<void> {
        return this.next(async ({ journal, participant }) => {
            const heard = turnedDown(payload, journal.all());
            if (heard.length > 0) await participant.heard(heard);
        });
    }

    /** Erase what is remembered of every change, or of those of some days. None of them can be undone after that. Throws if it could not be erased. */
    forget(days: readonly Span[] | null = null): Promise<void> {
        return this.turns.surely(async () => (await this.begun()).participant.forget(days === null ? undefined : wasAgreedIn(days, Date.now())));
    }

    // -- what becomes of a tab ----------------------------------------------------

    /** Another address is in a tab. If the tab was opened for somebody, this may say where to look for it later. */
    moves(step: Step): Promise<void> {
        return this.next(({ participant }) => participant.learn((inverse) => after(step, inverse)));
    }

    // -- the parts ----------------------------------------------------------------

    private next(work: (begun: Begun) => Promise<void>): Promise<void> {
        return this.turns.next(async () => { await work(await this.begun()); });
    }

    private async begin(): Promise<Begun> {
        await this.allowed.open();
        const store = new Store();
        const journal = new Journal(await store.load(), store.keep);
        const self: Self = { executor: "browser", boot: this.boot, instance: await this.ports.instance() };
        const participant = new Participant<ManifestAction>(journal, tabEffects({ run: this.run, opening: this.ports.opening, undoing: () => this.undoing }), {
            clock,
            gate: ({ revision }) => this.allowed.refusal(revision),
            word: (report) => wordReceipt(report, self, clock, () => crypto.randomUUID()),
            send: (body) => { this.ports.say("INTERVENTION_RECEIPT", batchOf(body)); },
            trouble: (error) => { console.warn("[cortex] a command could not be finished:", String(error)); },
        });
        return { self, journal, participant };
    }
}

function clock(): Moment {
    return { wall: Date.now(), mono: Math.round(performance.now() * 1_000_000) };
}
