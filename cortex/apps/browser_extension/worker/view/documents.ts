/**
 * Reads a document from Cortex, and takes from it what can be drawn.
 *
 * The app and the extension are updated together, but a browser may run the old
 * extension for a while. What a document says about where things stand, and what
 * somebody would agree to, has to be there and of the right kind. Otherwise the
 * whole document is left out, and the last good one stays: that is better than an
 * empty tab. Anything else of the wrong kind is dropped by itself.
 */
import type { Choice, DayView, Quieted, StepView, SuggestionView } from "@shared/generated/cortex_schemas";

/** This cannot be drawn. */
const NO = Symbol("no");
type Read = (value: unknown) => unknown;
type Fields = Readonly<Record<string, Read>>;

const is = (fits: (value: unknown) => boolean): Read => (value) => (fits(value) ? value : NO);
const text = is((value) => typeof value === "string");
const yesOrNo = is((value) => typeof value === "boolean");
const number = is((value) => typeof value === "number" && Number.isFinite(value));
/** Milliseconds a clock can show. */
const moment = is((value) => typeof value === "number" && value >= 0 && value <= 8.64e15);
const place = is((value) => Number.isInteger(value) && Number(value) >= 0 && Number(value) < 100);
const oneOf = (words: object): Read => is((value) => typeof value === "string" && Object.hasOwn(words, value));
/** It need not be there. */
const maybe = (read: Read): Read => (value) => (value === undefined || value === null ? value : read(value));
const list = (read: Read): Read => (value) => {
    const items = Array.isArray(value) ? value.map(read) : [NO];
    return items.includes(NO) ? NO : items;
};
/** `needed` has to be right. `others` are left out if they are not. */
const fields = (needed: Fields, others: Fields = {}): Read => (value) => {
    if (typeof value !== "object" || value === null || Array.isArray(value)) return NO;
    const found: Record<string, unknown> = { ...value };
    for (const [name, read] of Object.entries(needed)) {
        if (read(found[name]) === NO) return NO;
        found[name] = read(found[name]);
    }
    for (const [name, read] of Object.entries(others)) {
        found[name] = maybe(read)(found[name]);
        if (found[name] === NO) delete found[name];
    }
    return found;
};

/** Written like this, a list does not compile unless it names exactly what the schema names. */
type Words<Word extends string> = Readonly<Record<Word, true>>;
const KINDS: Words<Quieted["kind"]> = { quiet: true, pause: true, day: true };
const ACTS: Words<Choice["act"]> = { do: true, undo: true, ask: true, not_now: true, why: true, close: true, breathe: true };
const PHASES: Words<SuggestionView["phase"]> = { proposed: true, working: true, done: true, undoing: true, undone: true, nothing: true, unsure: true, gone: true };
const STATES: Words<StepView["state"]> = { proposed: true, working: true, done: true, undone: true, yours: true, failed: true, unsure: true };

/** How heavy a line is, at even distances from its beginning to its end. One such place has no distance. */
const weight = is((value) => Array.isArray(value) && value.length !== 1 && value.every(Number.isFinite));

const table = fields({
    start: moment, end: moment, now: maybe(moment), spoken: text,
    ticks: maybe(list(fields({ at: moment, label: text }))),
    lanes: maybe(list(fields({ label: text }, { note: text, here: yesOrNo }))),
    strokes: maybe(list(fields({ lane: place, start: moment, end: moment }, { weight }))),
    marks: maybe(list(fields({ lane: place, at: moment }))),
}, { underlined: list(fields({ lane: place, start: moment, end: moment, text })), agreed: fields({ at: moment, label: text }) });

/** Something to carry on with, today or tomorrow. */
const pickUp = fields({ id: text, title: text }, { detail: text, href: text, note: text });

const day = fields({
    rev: number, title: text, day: text, table,
    quieted: maybe(fields({ kind: oneOf(KINDS), title: text }, { detail: text, until: moment })),
}, {
    title_is_goal: yesOrNo, asks: yesOrNo, detail: text, date: text, hours24: yesOrNo, continue_from: text,
    told: list(text), begin: pickUp, pick_up: list(pickUp),
    week: list(fields({ date: text, label: text, total: text, table }, { detail: text })),
    recent_goals: list(text),
    // Whoever says anything here but no wants the words hidden.
    hide_words: (value) => value !== false,
});

const choice = fields({ act: oneOf(ACTS), label: text }, { marked: yesOrNo });

const suggestion = fields({
    rev: number, id: text, title: text, manifest_sha256: maybe(text), step_ids: maybe(list(text)), main: maybe(choice),
    phase: oneOf(PHASES),
    steps: maybe(list(fields({ id: text, text, where: text, state: oneOf(STATES) }))),
    ends: maybe(moment),
}, { text, note: text, asides: list(choice), why: list(text) });

export function readDay(value: unknown): DayView | null {
    const read = day(value);
    return read === NO ? null : read as DayView;
}

export function readSuggestion(value: unknown): SuggestionView | null {
    const read = suggestion(value);
    return read === NO ? null : read as SuggestionView;
}
