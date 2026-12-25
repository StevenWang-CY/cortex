/**
 * What one participant remembers about the work it was given.
 *
 * The twin of `countermand/journal.py`. A participant may die between any two
 * lines, and the commands that reach it may be late, repeated or out of order.
 * The journal is the part of it that survives, and its rules are the whole
 * safety argument:
 *
 *   - A change is written down before it is made, together with what is needed
 *     to take it back.
 *   - What came of a step and the report about it are one durable write.
 *   - A command to take something back counts even if there is nothing yet. The
 *     journal keeps a `void` entry, and the late original is refused.
 *   - No entry goes before its permission has ended. A command that comes twice
 *     is recognised until then, and answered as it was before.
 *   - What stands has its entry for as long as anybody may want it back, and so has
 *     what was left in its place: whoever asks for that hears that it was left. That
 *     there was nothing to take back would not be true.
 *   - An entry that goes leaves its place: when its coordinator gave the command,
 *     on a clock of that coordinator's own that only moves forward. All that was
 *     said up to there is over. No wall clock is asked, so one that was wrong, or
 *     is set, neither revives what was forgotten nor shuts out what is new.
 *
 * This module does no input or output and depends on nothing. Every change goes
 * to `keep` first. If that fails, the change did not happen.
 */

export type Json = null | boolean | number | string | readonly Json[] | { readonly [key: string]: Json };

/** What it takes to undo a step and to recognise what it changed. */
export type Inverse = { readonly [key: string]: Json };

/**
 * Of so many coordinators it is remembered how far they had come: of the one that
 * speaks, and of the latest others. Which of them speaks can change back, because
 * greetings travel like all other letters.
 */
export const COORDINATORS = 8;

/**
 * Where one step stands.
 *
 *   - `begun`: written down. The change may or may not have been made.
 *   - `done`: made, and looked at afterwards.
 *   - `failed`: refused, or looked at afterwards: nothing is there.
 *   - `undone`: made, then taken back.
 *   - `void`: taken back before it was ever begun.
 *   - `lost`: taken back while part of the memory is missing. It may have been
 *     made, and nobody knows how to undo it.
 *   - `left`: not taken back. It belongs to somebody else now, or is kept for good.
 */
export type Phase = "begun" | "done" | "failed" | "undone" | "void" | "lost" | "left";

/** Phases that ask nothing more of the participant. */
export const CLOSED: ReadonlySet<Phase> = new Set<Phase>(["failed", "undone", "void", "lost", "left"]);

/** When a coordinator said something, among all that it says. */
export interface Place {
    /** The coordinator process. Another one counts for itself. */
    readonly epoch: string;
    /** The moment, on a clock of that process that only moves forward. */
    readonly at: number;
}

/**
 * One permission to do one step. The step belongs to it alone: what comes under
 * another one is not done and not answered, as long as this one is known.
 */
export interface Permission {
    readonly step: string;
    readonly grant: string;
    /** A fingerprint of exactly what may be done. */
    readonly digest: string;
    /** From this moment on it is worth nothing. */
    readonly ends: number;
}

/** One report about a step. */
export interface Word {
    /** The command it answers. */
    readonly to: string;
    /** What it says, in one word. Two reports that say the same are no news. */
    readonly says: string;
    /** The exact message, so that repeating it repeats every letter. */
    readonly body: Json;
}

/** A report that is new. */
export interface News extends Word {
    /** Of two answers to one command, the higher number is the later word. */
    readonly number: number;
}

/** One step, as the participant remembers it. It outlives its permission. */
export interface Entry extends Permission {
    readonly phase: Phase;
    readonly inverse: Inverse;
    /** The latest report about this step. It is repeated until it is heard. */
    readonly word: Word | null;
    /** The number of the latest report. No two answers to a command share one. */
    readonly said: number;
    /** The coordinator has the latest report. */
    readonly heard: boolean;
    /** Where the command stands that began this entry, unless whoever wrote the entry did not know. */
    readonly place?: Place;
    /** After this moment nobody asks for it back. It is missing in what was never begun. */
    readonly until?: number;
}

/** One durable write. Apply all of it or none of it. */
export interface Change {
    readonly epoch: string | null;
    readonly forgotten: number;
    readonly put: Entry | null;
    readonly drop: readonly string[];
    /** What this coordinator had said up to that moment is over. */
    readonly over?: Place;
}

/** Everything that survives, and all a participant starts from. */
export interface Kept {
    readonly entries: readonly Entry[];
    /**
     * No permission that ends before this moment counts. It is set when part of
     * the memory is lost: what was lost may have been a refusal.
     */
    readonly forgotten: number;
    /** The coordinator process whose permissions are honoured. */
    readonly epoch: string | null;
    /**
     * Part of the memory could not be read, so a step that is not in it may
     * still have been made. This is kept like everything else: it stays true
     * until nothing from before can stand any more, which only the surface can know.
     */
    readonly damaged: boolean;
    /** What these coordinators had said up to that moment is over. */
    readonly over: readonly Place[];
}

export const NOTHING_KEPT: Kept = { entries: [], forgotten: 0, epoch: null, damaged: false, over: [] };

/** What is kept once `change` is written. A store writes this in one piece, and then remembers it. */
export function after(kept: Kept, change: Change): Kept {
    const entries = new Map(kept.entries.map((entry) => [entry.step, entry]));
    const places = [...change.drop.map((step) => entries.get(step)?.place), change.over];
    for (const step of change.drop) entries.delete(step);
    if (change.put) entries.set(change.put.step, change.put);
    return {
        ...kept,
        entries: [...entries.values()],
        forgotten: change.forgotten,
        epoch: change.epoch,
        over: passed(kept.over, places, change.epoch),
    };
}

/** What is over once these places are, the longest ago first. */
function passed(over: readonly Place[], dropped: readonly (Place | undefined)[], speaking: string | null): readonly Place[] {
    const latest = new Map(over.map((place) => [place.epoch, place]));
    const putLast = (place: Place): void => {
        latest.delete(place.epoch);
        latest.set(place.epoch, place);
    };
    for (const place of dropped) {
        if (!place) continue;
        const before = latest.get(place.epoch);
        putLast(before && before.at >= place.at ? before : place);
    }
    // The one that matters most is the last to go.
    const speaker = speaking === null ? undefined : latest.get(speaking);
    if (speaker) putLast(speaker);
    return [...latest.values()].slice(-COORDINATORS);
}

/** Nobody here knows the step. Hand this to `begin`, `refuse` or `void`. */
export interface Go {
    readonly asked: Permission;
    /** Where the command stands that names it. */
    readonly place: Place;
}

/** The caller broke the order in which a step may proceed. */
export class JournalError extends Error {
    override name = "JournalError";
}

/** The surviving memory of one participant. */
export class Journal {
    private kept: Kept;
    private readonly keep: (change: Change) => Promise<void>;

    constructor(kept: Kept, keep: (change: Change) => Promise<void>) {
        this.kept = kept;
        this.keep = keep;
    }

    // -- reading ---------------------------------------------------------------

    /** The coordinator process whose permissions are honoured. */
    get epoch(): string | null { return this.kept.epoch; }

    /** Part of the memory is missing. */
    get damaged(): boolean { return this.kept.damaged; }

    get(step: string): Entry | undefined { return this.kept.entries.find((entry) => entry.step === step); }

    all(): Entry[] { return [...this.kept.entries]; }

    /** Steps whose latest report nobody has confirmed. This is the outbox. */
    unheard(): Entry[] { return this.all().filter((entry) => entry.word !== null && !entry.heard); }

    // -- doing -----------------------------------------------------------------

    /**
     * Decide whether a command to do a step may proceed.
     *
     * An entry is the answer if this very permission was used before, and the
     * latest report in it is what there is to say. `null` means that it must not
     * be done, and that nothing can be said either: it is too late, or was given
     * by somebody who does not speak here, or the step belongs to another
     * permission. A step that is not known is either new, or so old that its entry
     * was dropped. Its place tells which.
     */
    admit(asked: Permission, place: Place, now: number): Go | Entry | null {
        const entry = this.get(asked.step);
        if (entry) return isAbout(entry, asked) ? entry : null;
        const speaks = place.epoch === this.epoch;
        const ended = asked.ends <= Math.max(now, this.kept.forgotten);
        return speaks && !ended && !this.isOver(place) ? { asked, place } : null;
    }

    /**
     * `admit` has turned a command away. If it was because its permission has ended, it is
     * over for good: the clock may be set back, and the command come once more.
     */
    async miss(asked: Permission, place: Place, now: number): Promise<void> {
        if (this.get(asked.step) || asked.ends > now || place.epoch !== this.epoch || this.isOver(place)) return;
        await this.write({ epoch: this.epoch, forgotten: this.kept.forgotten, put: null, drop: [], over: place });
    }

    /** Write down that a step is about to be made. Call before making it. Nobody asks for it back after `until`. */
    async begin(go: Go, inverse: Inverse, until: number): Promise<Entry> {
        return this.put({ ...this.fresh(go, "begun"), inverse, until });
    }

    /** Write down that a step will not be made. */
    async refuse(go: Go, news: News | null): Promise<Entry> {
        return this.put(told(this.fresh(go, "failed"), news));
    }

    /** More is known now about undoing a step that stands, or may stand. */
    async amend(step: string, inverse: Inverse, news: News | null = null): Promise<Entry> {
        return this.put(told({ ...this.expect(step, "begun", "done"), inverse }, news));
    }

    /** The change was made. Whoever looked at it says so in `news`. */
    async finish(step: string, news: News | null): Promise<Entry> {
        return this.close(step, "done", news, "begun");
    }

    // -- taking back -----------------------------------------------------------

    /**
     * Find what a command to take a step back is about.
     *
     * `asked` names the permission that is taken back, and `place` is where this
     * command stands, which is later. Whoever gets a `Go` hands it to `void`.
     * `null` means that the step belongs to another permission.
     */
    recall(asked: Permission, place: Place): Go | Entry | null {
        const entry = this.get(asked.step);
        if (!entry) return { asked, place };
        return isAbout(entry, asked) ? entry : null;
    }

    /** Taken back before it was begun. If the original comes after all, it is refused. */
    async void(go: Go, news: News | null): Promise<Entry> {
        return this.put(told(this.fresh(go, this.damaged ? "lost" : "void"), news));
    }

    /** Nothing is there. */
    async fail(step: string, news: News | null): Promise<Entry> {
        return this.close(step, "failed", news, "begun");
    }

    /** The change was taken back. */
    async undone(step: string, news: News | null): Promise<Entry> {
        return this.close(step, "undone", news, "begun", "done");
    }

    /** The change now belongs to somebody else. It stays, and how to undo it is forgotten. */
    async leave(step: string, news: News | null): Promise<Entry> {
        return this.put(told({ ...this.expect(step, "begun", "done"), phase: "left", inverse: {} }, news));
    }

    /** Whatever is there is kept for good, so it can no longer be taken back. */
    async release(step: string): Promise<void> {
        const entry = this.get(step);
        if (entry && !CLOSED.has(entry.phase)) await this.put({ ...entry, phase: "left", inverse: {}, heard: true });
    }

    /**
     * Nobody has said that it is kept, and nobody asks for it any more. Forget how to
     * undo it. If somebody asks all the same, they hear until then that it was left.
     */
    async letGo(step: string, until: number): Promise<void> {
        await this.put({ ...this.expect(step, "begun", "done"), phase: "left", until, inverse: {}, word: null, heard: true });
    }

    // -- reporting -------------------------------------------------------------

    /** Replace the latest report. Where the step stands does not change. */
    async say(step: string, news: News): Promise<Entry> {
        return this.put(told(this.expect(step, "begun", "done", ...CLOSED), news));
    }

    /**
     * The coordinator has the report with this number. An answer to an earlier
     * report says nothing about the latest one.
     */
    async hear(step: string, number: number): Promise<void> {
        const entry = this.get(step);
        if (entry && entry.said === number && !entry.heard) await this.put({ ...entry, heard: true });
    }

    // -- forgetting ------------------------------------------------------------

    /**
     * Forget steps whose story and whose permission are over.
     *
     * Nobody has to have heard of the end. Where nothing is left, "there is nothing
     * to take back" stays the right answer without the entry. What was left in place
     * must be understood first, and then it is still known for as long as somebody may
     * ask for it, without the words of its last report. Reports about the steps in
     * `spare` have only just been sent, and get their time to arrive.
     */
    async sweep(now: number, spare: Iterable<string> = []): Promise<string[]> {
        const spared = new Set(spare);
        const over = this.all().filter((entry) => now >= entry.ends && CLOSED.has(entry.phase)
            && (entry.heard || entry.phase !== "left") && !spared.has(entry.step));
        const isKnown = ({ phase, until = 0 }: Entry): boolean => phase === "left" && now < until;
        for (const entry of over) if (isKnown(entry) && entry.word !== null) await this.put({ ...entry, word: null });
        const gone = over.filter((entry) => !isKnown(entry)).map((entry) => entry.step);
        if (gone.length > 0) await this.write({ epoch: this.epoch, forgotten: this.kept.forgotten, put: null, drop: gone });
        return gone;
    }

    /** Forget every step, whatever came of it, or only those of `which` this is true. What was said about them so far is over. */
    async forget(which: (entry: Entry) => boolean = () => true): Promise<void> {
        const steps = this.all().filter(which).map(({ step }) => step);
        if (steps.length > 0) await this.write({ epoch: this.epoch, forgotten: this.kept.forgotten, put: null, drop: steps });
    }

    /**
     * This coordinator speaks from now on, and only its permissions count.
     *
     * What was lost with part of the memory had been granted by the one before, so
     * it no longer matters. But if nobody knows who that was, it may have been this one.
     */
    async turn(epoch: string): Promise<void> {
        if (epoch === this.epoch) return;
        await this.write({ epoch, forgotten: this.epoch === null ? this.kept.forgotten : 0, put: null, drop: [] });
    }

    // -- internals ---------------------------------------------------------------

    private isOver(place: Place): boolean {
        return this.kept.over.some(({ epoch, at }) => epoch === place.epoch && place.at <= at);
    }

    private fresh({ asked: { step, grant, digest, ends }, place }: Go, phase: Phase): Entry {
        if (this.get(step)) throw new JournalError(`step ${step} is already known`);
        return { step, grant, digest, ends, phase, inverse: {}, word: null, said: 0, heard: false, place };
    }

    private expect(step: string, ...phases: readonly Phase[]): Entry {
        const entry = this.get(step);
        if (!entry || !phases.includes(entry.phase)) {
            throw new JournalError(`step ${step} is ${entry?.phase ?? "missing"}, expected ${phases.join(" or ")}`);
        }
        return entry;
    }

    private async close(step: string, phase: Phase, news: News | null, ...before: readonly Phase[]): Promise<Entry> {
        return this.put(told({ ...this.expect(step, ...before), phase }, news));
    }

    private async put(entry: Entry): Promise<Entry> {
        await this.write({ epoch: this.epoch, forgotten: this.kept.forgotten, put: entry, drop: [] });
        return entry;
    }

    private async write(change: Change): Promise<void> {
        await this.keep(change);
        this.kept = after(this.kept, change);
    }
}

function isAbout(entry: Entry, asked: Permission): boolean {
    return entry.grant === asked.grant && entry.digest === asked.digest;
}

/** The entry has the number, and its word need not. After an update an entry may have a number and no word. */
function told(entry: Entry, news: News | null): Entry {
    if (news === null) return entry;
    const { number, to, says, body } = news;
    return { ...entry, word: { to, says, body }, said: number, heard: false };
}

// -- reading what survived -------------------------------------------------------

/**
 * Read what a store wrote.
 *
 * One unreadable entry must not take the others with it, and must not pass
 * unnoticed either. What was lost may have been a refusal, so every permission
 * that could still be good now is refused until the longest one has ended.
 */
export function readKept(raw: unknown, now: number, longestPermission: number): Kept {
    if (raw === undefined || raw === null) return NOTHING_KEPT;
    const { entries, forgotten, epoch, damaged, over = [] } = raw as Fields;
    const [read, places] = [readable(entries, isEntry), readable(over, isPlace)];
    const whole = read.whole && places.whole && Number.isSafeInteger(forgotten);
    return {
        entries: read.good,
        forgotten: whole ? Number(forgotten) : now + longestPermission,
        epoch: typeof epoch === "string" ? epoch : null,
        damaged: !whole || damaged === true,
        over: places.good,
    };
}

type Fields = { readonly [key: string]: unknown };

function readable<T>(list: unknown, is: (value: unknown) => value is T): { readonly good: T[]; readonly whole: boolean } {
    const listed: readonly unknown[] = Array.isArray(list) ? list : [];
    const good = listed.filter(is);
    return { good, whole: Array.isArray(list) && good.length === listed.length };
}

function isEntry(value: unknown): value is Entry {
    if (!isFields(value)) return false;
    return [value.step, value.grant, value.digest].every((name) => typeof name === "string")
        && (value.phase === "begun" || value.phase === "done" || CLOSED.has(value.phase as Phase))
        && Number.isSafeInteger(value.ends) && Number.isSafeInteger(value.said)
        && typeof value.heard === "boolean"
        && isFields(value.inverse)
        && (value.word === null || isWord(value.word))
        && (value.place === undefined || isPlace(value.place))
        && (value.until === undefined || Number.isSafeInteger(value.until));
}

function isWord(value: unknown): value is Word {
    return isFields(value) && typeof value.to === "string" && typeof value.says === "string" && value.body !== undefined;
}

function isPlace(value: unknown): value is Place {
    return isFields(value) && typeof value.epoch === "string" && Number.isFinite(value.at);
}

function isFields(value: unknown): value is Fields {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}
