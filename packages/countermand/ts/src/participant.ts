/**
 * Carries out commands to do and to undo, and survives dying at any line.
 *
 * One queue, one command at a time, and for every step the same order: write
 * down, act, look, write down what was seen together with the report, send.
 * Wherever the process dies, the journal then knows what may have happened, and
 * looking at the world settles the rest.
 *
 * A repeated or late command never causes a second report. It is answered with
 * the latest one, word for word, and that one is repeated until it is heard. A
 * command that does not count is not answered at all. Its coordinator has a
 * deadline of its own, and what is said here could contradict something that is
 * already forgotten.
 *
 * The twin of `countermand/participant.py`. The stories in `contracts/participant`
 * hold both to the same behaviour.
 */
import { CLOSED, type Entry, type Inverse, type Journal, type Json, type News, type Permission, type Place } from "./journal";

/** How much may be remembered to undo one step, in bytes of JSON without spaces. */
export const INVERSE_LIMIT = 16_384;

/**
 * Answers the command to do. A command to undo gets it only from somebody who has
 * lost their memory: that is a guess, and outranks nothing.
 */
const FIRST_NUMBER = 1;

/**
 * Belongs to the one answer that is always final: nothing is left of a step that
 * nobody here remembers. An empty memory cannot know which numbers were used, so no
 * other answer may ever have this one.
 */
const LAST_NUMBER = 100;

/**
 * What is approved together and fails together is put back together, within this
 * time. Later, whatever is in front of the person is theirs.
 */
const SAME_MOMENT_MS = 10_000;

/** Whether a change made at `since` still counts as happening now. */
export function sameMoment(since: unknown, now: number): boolean {
    return typeof since === "number" && now >= since && now - since < SAME_MOMENT_MS;
}

/**
 * So long the word of a person holds. What they ask back goes although it is in use.
 * But an undo may have to wait, for a process that is not running, and whoever comes
 * back to a thing hours later uses it for a reason.
 */
export const WORD_HOLDS_MS = 600_000;

/**
 * Whether what a person asked for at `since` still counts as their word. If the clock
 * was set back in between, nobody can tell, and it does not.
 */
export function wordHolds(since: number, now: number): boolean {
    return now >= since && now - since < WORD_HOLDS_MS;
}

// -- commands ----------------------------------------------------------------------

/** One step to be made. */
export interface Step<Act> extends Permission { readonly act: Act }

/** Make these changes. */
export interface Do<Act> {
    /** Who grants it, and when. What was granted later stands later. */
    readonly place: Place;
    /** The consent it was granted under. The number grows when consent changes. */
    readonly revision: number;
    /**
     * So many milliseconds after a permission has ended, whoever sends this does not ask
     * for its change any more. The participant lets go of what is older.
     */
    readonly letGoAfter: number;
    readonly steps: readonly Step<Act>[];
}

/** Take these changes back. */
export interface Undo {
    readonly id: string;
    readonly why: string;
    /** The person asked for this. If nobody did, what they use now stays. */
    readonly asked: boolean;
    /**
     * When it was asked for, by the clock on the wall. The word of a person holds for ten
     * minutes. After that it is an undo like any other.
     */
    readonly since: number;
    /** Who wants them back, and since when. That is later than they were granted. */
    readonly place: Place;
    readonly steps: readonly Permission[];
}

// -- what an effect answers --------------------------------------------------------

/** All is as it should be, and `seen` is what was looked at to know that. `detail` is a sentence for the person. */
interface Verified { readonly detail: string; readonly seen: Json }
/** It did not work out. `code` is a word for programs, `detail` a sentence for the person. */
interface Failure { readonly code: string; readonly detail: string }

/** It can be done here, and this is what it takes to undo it. */
export interface Ready { readonly kind: "ready"; readonly inverse: Inverse }
/** Something was made, finished or not, and this is what undoes it. */
export interface Standing { readonly kind: "standing"; readonly inverse: Inverse }
/** Nothing is there. */
export interface Absent { readonly kind: "absent" }
/** The change was made. */
export interface Made extends Verified { readonly kind: "made" }
/** It was so before. Nothing was changed, so there is nothing to undo. */
export interface Already extends Verified { readonly kind: "already" }
/** The change was taken back. */
export interface Undone extends Verified { readonly kind: "undone" }
/** It is gone already. */
export interface Gone extends Verified { readonly kind: "gone" }
/** There is nothing to take back. It was never made, or nobody here remembers it. */
export interface Nothing extends Verified { readonly kind: "nothing" }
/** It stays, because somebody else has changed it or is using it. */
export interface Left extends Verified { readonly kind: "left" }
/** It will not be done, and nothing was touched. */
export interface Refused extends Failure { readonly kind: "refused" }
/** It was tried, and nothing is changed. */
export interface Unmade extends Failure { readonly kind: "unmade" }
/** Nobody can tell whether something is changed. */
export interface Unsure extends Failure { readonly kind: "unsure" }
/** It could not be taken back. It is worth trying again. */
export interface Stuck extends Failure { readonly kind: "stuck" }

export type Outcome = Made | Already | Undone | Gone | Nothing | Left | Refused | Unmade | Unsure | Stuck;

/**
 * The only part that touches the world.
 *
 * An error that is thrown counts as not knowing: whatever was being done may
 * have happened.
 *
 * Everything else waits for the call at hand, so every call has to come to an end.
 * What could hang needs a time limit of its own, and throws when that has passed.
 * As long as the change could still be made after that, `find` must not say that
 * nothing is there. And no call may await its own participant, which waits for it.
 */
export interface Effects<Act> {
    /** Look, do not touch: can it be done here, and what would undo it? */
    prepare(act: Act): Promise<Ready | Already | Refused>;
    /**
     * Make the change. Call `amend` as soon as more is known about undoing it. That
     * throws if it cannot be written down, or takes more than `INVERSE_LIMIT`.
     */
    make(act: Act, inverse: Inverse, amend: (inverse: Inverse) => Promise<void>): Promise<Made | Unmade | Unsure>;
    /** The process died while making it. Look, do not touch: what is there? */
    find(inverse: Inverse): Promise<Standing | Absent | Unsure>;
    /**
     * Take it back, unless somebody else has changed it since. If nobody `asked`
     * for it, or that is too long ago, being in use is reason enough to leave it.
     *
     * Looking and taking have to be one act where the other side allows it. A change
     * that falls between the two is lost otherwise.
     */
    undo(inverse: Inverse, asked: boolean): Promise<Undone | Gone | Left | Stuck>;
}

// -- everything else around a participant ------------------------------------------

/** Now, on two clocks. */
export interface Moment {
    /** Milliseconds. It can be wrong, and it can jump. */
    readonly wall: number;
    /** Nanoseconds that only move forward, to say how long something took. */
    readonly mono: number;
}

/** What is to be said about one step, before it is worded for the wire. */
export interface Report {
    /** The command it answers: the grant of a step, or the id of an undo. */
    readonly to: string;
    /** The reason given for the undo. `null` when this answers a command to do. */
    readonly why: string | null;
    readonly step: Permission;
    readonly outcome: Outcome;
    /** Of two answers to one command, the higher number is the later word. */
    readonly number: number;
    /**
     * When work on it began. `null` if there was none, because the answer follows
     * from the command alone. It may be given again after everything about the
     * step was forgotten, and must then read the same: no clock, no chance.
     */
    readonly since: Moment | null;
}

/** What a participant needs from the program it lives in. */
export interface Host<Act> {
    clock(): Moment;
    /** This participant's own reasons not to act: it is paused, may only suggest, or consent was withdrawn. */
    gate(command: Do<Act>): Refused | null;
    /** Write the message. It is kept, and repeated exactly like this. */
    word(report: Report): Promise<Json>;
    /** Pass a message on. It may get lost; it is repeated until it is heard. */
    send(body: Json): void;
    /** Something could not be finished. This is for a log: nothing was promised, and the coordinator will ask again. */
    trouble(error: unknown): void;
}

/** Whoever can change something, at the far end of an unreliable wire. */
export class Participant<Act> {
    private readonly journal: Journal;
    private readonly effects: Effects<Act>;
    private readonly host: Host<Act>;
    private speaking: string | null;
    private queue: Promise<void> = Promise.resolve();

    constructor(journal: Journal, effects: Effects<Act>, host: Host<Act>) {
        this.journal = journal;
        this.effects = effects;
        this.host = host;
        this.speaking = journal.epoch;
    }

    // -- what the coordinator says -------------------------------------------------

    /**
     * The coordinator can be reached, for the first time or again.
     *
     * Say so before anything it sends is handed on. What the one before it had
     * granted is worth nothing from now on, so greetings must not overtake each
     * other. On one connection at a time they do not.
     */
    connected(epoch: string): Promise<void> {
        this.speaking = epoch;
        return this.inTurn(() => this.catchUp());
    }

    do(command: Do<Act>): Promise<void> {
        return this.inTurn(async () => {
            await this.listen();
            for (const step of command.steps) this.repeat(await this.doStep(command, step));
            await this.letGo(command.letGoAfter);
            await this.tidy(command.steps);
        });
    }

    undo(command: Undo): Promise<void> {
        return this.inTurn(async () => {
            for (const step of command.steps) this.repeat(await this.undoStep(command, step));
            await this.tidy(command.steps);
        });
    }

    /** The coordinator has these reports, each named by its step and the number it carried. */
    heard(reports: Iterable<{ readonly step: string; readonly said: number }>): Promise<void> {
        return this.inTurn(async () => {
            for (const { step, said } of reports) await this.journal.hear(step, said);
            await this.tidy();
        });
    }

    /** Whatever these steps have changed is kept for good. The coordinator no longer offers to undo it. */
    release(steps: Iterable<string>): Promise<void> {
        return this.inTurn(async () => {
            for (const step of steps) await this.journal.release(step);
            await this.tidy();
        });
    }

    /**
     * More has become known about undoing what stands, for example where it is by now.
     *
     * `better` gets what is remembered of one change after the other, and gives back what
     * is to be remembered instead, or null if that is the same as before.
     */
    learn(better: (inverse: Inverse) => Inverse | null | Promise<Inverse | null>): Promise<void> {
        return this.inTurn(async () => {
            for (const { step, phase, inverse: known } of this.journal.all()) {
                const inverse = CLOSED.has(phase) ? null : await better(known);
                if (inverse !== null && fits(inverse)) await this.journal.amend(step, inverse);
            }
        });
    }

    /**
     * Remember nothing of any step, or of those of `which` this is true. Whatever stands
     * stays, and what was asked for until now is not done if it comes once more. It throws
     * if that could not be written down.
     */
    forget(which?: (entry: Entry) => boolean): Promise<void> {
        const mine = this.queue.then(() => this.journal.forget(which));
        this.queue = mine.catch(() => undefined);
        return mine;
    }

    // -- doing ---------------------------------------------------------------------

    /** Make one step. Returns the entry whose report is due, if there is one. */
    private async doStep(command: Do<Act>, step: Step<Act>): Promise<Entry | null> {
        const since = this.host.clock();
        const report = (outcome: Outcome): Promise<News> =>
            this.word({ to: step.grant, why: null, step, outcome, number: FIRST_NUMBER, since });

        const admitted = this.journal.admit(step, command.place, since.wall);
        if (admitted === null) {
            await this.journal.miss(step, command.place, since.wall);
            return null;
        }
        if ("phase" in admitted) return isUnsettled(admitted) ? this.settle(admitted) : admitted;
        const ready = this.host.gate(command) ?? await this.prepare(step.act);
        if (ready.kind !== "ready") return this.journal.refuse(admitted, await report(ready));
        // Looking may have taken a while. The permission has to last until now.
        const byNow = this.host.clock().wall;
        if (this.journal.admit(step, command.place, byNow) === null) {
            await this.journal.miss(step, command.place, byNow);
            return null;
        }
        await this.journal.begin(admitted, ready.inverse, step.ends + command.letGoAfter);
        const made = await this.make(step, ready.inverse);
        const news = await report(made);
        if (made.kind === "made") return this.journal.finish(step.step, news);
        if (made.kind === "unmade") return this.journal.fail(step.step, news);
        return this.journal.say(step.step, news);
    }

    private async prepare(act: Act): Promise<Ready | Already | Refused> {
        try {
            const ready = await this.effects.prepare(act);
            if (ready.kind === "ready" && !fits(ready.inverse)) {
                return { kind: "refused", code: "inverse_too_large", detail: "Undoing this would take too much to remember" };
            }
            return ready;
        } catch (error) {
            return { kind: "refused", code: "cannot_prepare", detail: textOf(error) };
        }
    }

    private async make(step: Step<Act>, inverse: Inverse): Promise<Made | Unmade | Unsure> {
        const amend = async (better: Inverse): Promise<void> => {
            if (!fits(better)) throw new Error("undoing this would take too much to remember");
            await this.journal.amend(step.step, better);
        };
        try {
            return await this.effects.make(step.act, inverse, amend);
        } catch (error) {
            return { kind: "unsure", code: "interrupted", detail: textOf(error) };
        }
    }

    // -- after a death ---------------------------------------------------------------

    /** Settle what a death left open, then repeat what nobody confirmed. */
    private async catchUp(): Promise<void> {
        await this.listen();
        for (const entry of this.journal.all()) if (isUnsettled(entry)) await this.settle(entry);
        for (const entry of this.journal.unheard()) this.repeat(entry);
        await this.tidy();
    }

    /** Honour whoever speaks now, also if writing that down failed before. */
    private async listen(): Promise<void> {
        if (this.speaking !== null) await this.journal.turn(this.speaking);
    }

    /**
     * The process died while making this. Look, and say so at once rather than
     * when the coordinator's deadline has passed.
     */
    private async settle(entry: Entry): Promise<Entry> {
        const found = await this.find(entry.inverse);
        const report = (outcome: Outcome): Promise<News> =>
            this.word({ to: entry.grant, why: null, step: entry, outcome, number: entry.said + 1, since: this.host.clock() });
        if (found.kind === "absent") {
            const news = await report({ kind: "unmade", code: "interrupted", detail: "It was interrupted, and nothing of it is there" });
            return this.journal.fail(entry.step, news);
        }
        const news = await report({ kind: "unsure", code: "interrupted", detail: "Stopped while the change was being made" });
        if (found.kind === "standing" && fits(found.inverse)) return this.journal.amend(entry.step, found.inverse, news);
        return this.journal.say(entry.step, news);
    }

    private async find(inverse: Inverse): Promise<Standing | Absent | Unsure> {
        try {
            return await this.effects.find(inverse);
        } catch (error) {
            return { kind: "unsure", code: "cannot_tell", detail: textOf(error) };
        }
    }

    // -- undoing ---------------------------------------------------------------------

    /** Take one step back. Returns the entry whose report is due, if there is one. */
    private async undoStep(command: Undo, step: Permission): Promise<Entry | null> {
        const since = this.host.clock();
        const entry = this.journal.recall(step, command.place);
        if (entry === null) return null;
        if (!("phase" in entry)) return this.journal.void(entry, await this.blank(command, step, this.journal.damaged));

        const number = Math.max(entry.said, FIRST_NUMBER) + 1;
        const report = (outcome: Outcome): Promise<News> =>
            this.word({ to: command.id, why: command.why, step, outcome, number, since });
        if (CLOSED.has(entry.phase)) {
            if (entry.word?.to === command.id) return entry;
            if (entry.phase === "void" || entry.phase === "lost") {
                return this.journal.say(step.step, await this.blank(command, step, entry.phase === "lost"));
            }
            return number >= LAST_NUMBER ? entry : this.journal.say(step.step, await report(closed(entry)));
        }
        const outcome = await this.reverse(entry, command.asked && wordHolds(command.since, since.wall));
        const news = await report(outcome);
        if (outcome.kind === "stuck") {
            // The same obstacle again is no news, and one number has to be left for
            // the end of the story.
            const oldNews = entry.word?.to === news.to && entry.word.says === news.says;
            if (oldNews || number + 1 >= LAST_NUMBER) return entry;
            return this.journal.say(step.step, news);
        }
        if (outcome.kind === "left") return this.journal.leave(step.step, news);
        if (outcome.kind === "nothing") return this.journal.fail(step.step, news);
        return this.journal.undone(step.step, news);
    }

    /**
     * Answer for a step this journal knows nothing about.
     *
     * It was never made, or it is closed and forgotten. Nothing is there in either
     * case, and nothing ever will be, so this outranks every earlier report. If
     * memory was `lost`, that is no more than a guess, and outranks nothing.
     */
    private blank(command: Undo, step: Permission, lost: boolean): Promise<News> {
        const outcome: Outcome = lost
            ? { kind: "stuck", code: "memory_lost", detail: "Part of what was remembered here cannot be read" }
            : { kind: "nothing", detail: "There was nothing to take back", seen: null };
        const number = lost ? FIRST_NUMBER : LAST_NUMBER;
        return this.word({ to: command.id, why: command.why, step, outcome, number, since: null });
    }

    /** Take back what this participant wrote down itself. Nothing in a command says how to undo anything. */
    private async reverse(entry: Entry, asked: boolean): Promise<Undone | Gone | Nothing | Left | Stuck> {
        let inverse = entry.inverse;
        if (entry.phase === "begun") {
            const found = await this.find(inverse);
            if (found.kind === "absent") return { kind: "nothing", detail: "Nothing of it is there", seen: null };
            if (found.kind === "unsure") return { ...found, kind: "stuck" };
            inverse = found.inverse;
            // The next look may not find it again.
            if (fits(inverse)) await this.journal.amend(entry.step, inverse);
        }
        try {
            return await this.effects.undo(inverse, asked);
        } catch (error) {
            return { kind: "stuck", code: "interrupted", detail: textOf(error) };
        }
    }

    // -- reporting -------------------------------------------------------------------

    private async word(report: Report): Promise<News> {
        const { outcome, to, number } = report;
        const says = "code" in outcome ? `${outcome.kind}: ${outcome.code}` : outcome.kind;
        return { to, number, says, body: await this.host.word(report) };
    }

    /** Send the latest report. If that fails, nothing else has to wait for it. */
    private repeat(entry: Entry | null): void {
        if (!entry?.word) return;
        try {
            this.host.send(entry.word.body);
        } catch (error) {
            this.host.trouble(error);
        }
    }

    /**
     * Stop looking after changes that nobody asks for any more.
     *
     * The coordinator says when a change is kept, but a journal must not grow for ever if
     * it does not. Only doing makes it grow. Once the coordinator is back would be too
     * early, because the undo that has waited for this participant comes next.
     */
    private async letGo(after: number): Promise<void> {
        const now = this.host.clock().wall;
        for (const { step, phase, ends } of this.journal.all()) {
            if (!CLOSED.has(phase) && now - ends > after) await this.journal.letGo(step, now + after);
        }
    }

    /** Forget what is over, but not what was said a moment ago. */
    private async tidy(justNamed: readonly Permission[] = []): Promise<void> {
        await this.journal.sweep(this.host.clock().wall, justNamed.map(({ step }) => step));
    }

    // -- one at a time ---------------------------------------------------------------

    /**
     * Do this once everything that came before is through. A turn that fails, for
     * example because the disk is full, promised nothing.
     */
    private inTurn(work: () => Promise<void>): Promise<void> {
        const mine = this.queue.then(work).catch((error: unknown) => this.host.trouble(error));
        this.queue = mine.catch(() => undefined);
        return mine;
    }
}

/**
 * The process died over it, and nobody has looked yet what came of it. Once
 * something was said about that, looking again is no news.
 */
function isUnsettled({ phase, word }: Entry): boolean {
    return phase === "begun" && word === null;
}

/** Answer another command to undo a step whose story is over. */
function closed(entry: Entry): Gone | Nothing | Left {
    if (entry.phase === "left") return { kind: "left", detail: "It was left as it is", seen: null };
    if (entry.phase === "undone") return { kind: "gone", detail: "It is gone already", seen: null };
    return { kind: "nothing", detail: "Nothing of it is there", seen: null };
}

/** Whether this is little enough to be remembered. */
function fits(inverse: Inverse): boolean {
    return new TextEncoder().encode(JSON.stringify(inverse)).length <= INVERSE_LIMIT;
}

/** Some errors have no text, but all have a name. */
function textOf(error: unknown): string {
    return error instanceof Error ? error.message || error.name : String(error);
}
