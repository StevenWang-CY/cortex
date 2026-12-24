/** The documents of `contracts/views.json`: one for every state a surface has to draw. */
import type { DayView, SuggestionView } from "../../between/snapshot";
import views from "../../../../../contracts/views.json";

const { day, suggestion } = views as unknown as {
    readonly day: Readonly<Record<string, DayView>>;
    readonly suggestion: Readonly<Record<string, SuggestionView>>;
};

export const DAYS = day;
export const SUGGESTIONS = suggestion;

/** The time and the place the documents were written for. */
export const ZONE = "Europe/Berlin";

export function dayNamed(name: string): DayView {
    const found = day[name];
    if (!found) throw new Error(`contracts/views.json has no day "${name}"`);
    return found;
}

export const QUESTION = "What are you working on?";

/** The first line of a day on every page, and what stands under it. Where a goal could be, the first line asks for one. If the document says something else there, that stands under it. */
export function topOf(name: string): readonly [title: string, under: string] {
    const { title, detail, quieted } = dayNamed(name);
    if (name === "no goal") return [QUESTION, `${title} ${detail ?? ""}`];
    return [title, quieted?.kind === "quiet" ? `${quieted.title}.` : detail ?? ""];
}

export function suggestionNamed(name: string): SuggestionView {
    const found = suggestion[name];
    if (!found) throw new Error(`contracts/views.json has no suggestion "${name}"`);
    return found;
}

/** When a day was drawn. */
export function momentOf({ table }: DayView): number {
    return table.now ?? table.end;
}

// -- what the example is about: its words are the contract's, and may change

const { title: goal, pick_up: [file] = [] } = dayNamed("two Macs");
export const GOAL = goal;
/** The place in a file one could carry on with, and how its button reads. */
export const FILE = file?.title ?? "";
export const FILE_ROW = `${FILE}${file?.note ?? file?.detail ?? ""}`;
export const DO = suggestionNamed("proposed").main?.label ?? "";
