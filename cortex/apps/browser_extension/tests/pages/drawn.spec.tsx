/** Whatever a document says that is let through, the pages can draw it: nothing breaks, and nothing shows that is no text. */
import { render } from "preact";
import { act } from "preact/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Goal, useGoal } from "@shared/ui/goal";
import type { DayView } from "../../between/snapshot";
import { NewTab } from "../../pages/newtab/page";
import { Popup } from "../../pages/popup/page";
import { asOf } from "../../pages/today";
import { readDay, readSuggestion } from "../../worker/view/documents";
import { dayNamed, momentOf, suggestionNamed } from "../support/documents";
import { SITES } from "../support/page";

/** What stands somewhere instead of what should. Nothing at all is one of them. */
const VALUES: readonly (string | undefined)[] = [undefined, "null", "0", "1.5", '""', '"x"', "true", "[]", "{}", "[0]", "[null]", "[{}]", '{"a":1}', "1e308", "-1"];
type Path = readonly (string | number)[];

function* paths(value: unknown, path: Path = []): Generator<Path> {
    if (path.length > 0) yield path;
    if (path.length > 5 || typeof value !== "object" || value === null) return;
    const inside = Array.isArray(value) ? value.slice(0, 2).entries() : Object.entries(value);
    for (const [key, inner] of inside) yield* paths(inner, [...path, key]);
}

function changed(document_: object, path: Path, text: string | undefined): unknown {
    const copy = JSON.parse(JSON.stringify(document_)) as Record<string, unknown>;
    let at: Record<string | number, unknown> = copy;
    for (const step of path.slice(0, -1)) at = at[step] as Record<string | number, unknown>;
    const last = path.at(-1) ?? "";
    if (text === undefined) delete at[last];
    else at[last] = JSON.parse(text) as unknown;
    // A list with a hole in it does not come over any line.
    return JSON.parse(JSON.stringify(copy));
}

const none = (): undefined => undefined;
/** Somebody writes the goal of this day. */
const Writing = ({ day }: { day: DayView }) => <Goal {...useGoal(day, true, none, none)} />;
const does = { onAct: none, onPause: none, onPick: none, onGoal: none, onStay: none, onSite: none, onAnother: () => Promise.resolve(true), onHelp: none };
const stands = { apart: null, unknown: false, hidden: false, staying: false, waiting: "Eleven sites will wait.", sites: SITES, here: "" };

beforeEach(() => { vi.spyOn(console, "error").mockReturnValue(undefined); });
afterEach(() => { document.body.innerHTML = ""; });

/** What is wrong with it, if anything is. */
function trouble(page: Parameters<typeof render>[0]): string | null {
    const root = document.createElement("div");
    document.body.replaceChildren(root);
    try {
        void act(() => { render(page, root); });
        return /.{0,60}(?:NaN|\[object|undefined).{0,40}/.exec(root.innerHTML)?.[0] ?? null;
    } catch (error) {
        return String(error).split("\n")[0] ?? "it broke";
    } finally {
        void act(() => { render(null, root); });
    }
}

/** What is left of a document after each of these changes, if it is let through at all. Many of them leave the same. */
function* readAll<View>(good: object, read: (value: unknown) => View | null): Generator<readonly [what: string, View]> {
    const seen = new Set<string>();
    for (const path of paths(good)) for (const value of VALUES) {
        const view = read(changed(good, path, value)), text = JSON.stringify(view);
        if (view === null || seen.has(text)) continue;
        seen.add(text);
        yield [`${path.join(".")} = ${value ?? "nothing"}`, view];
    }
}

describe("every day that is let through", () => {
    it.each(["two Macs", "paused", "the day after", "day ended", "tomorrow is set"])("%s", { timeout: 40_000 }, (name) => {
        const good = { recent_goals: ["one", "two"], ...dayNamed(name) }, now = momentOf(dayNamed(name));
        const bad: string[] = [];
        let drawn = 0;
        for (const [what, day] of readAll(good, readDay)) {
            drawn += 1;
            const today = asOf(day, now), tomorrow = asOf(day, now + 86_400_000);
            const newTab = { apart: null, unknown: false, hidden: false, suggestion: null, staying: "", width: 1_280, draw: false, onPause: none, onPick: none, onGoal: none, onLeave: none, onHelp: none };
            for (const [where, page] of [
                ["popup", <Popup {...stands} day={today} suggestion={null} {...does} />],
                ["goal", <Writing day={today} />],
                ["new tab", <NewTab {...newTab} day={today} />],
                ["tomorrow", <NewTab {...newTab} day={tomorrow} />],
            ] as const) {
                const wrong = trouble(page);
                if (wrong) bad.push(`${where}, ${what}: ${wrong}`);
            }
        }
        expect(drawn).toBeGreaterThan(200);
        expect(bad).toEqual([]);
    });
});

describe("every suggestion that is let through", () => {
    it.each(["proposed", "two steps", "done", "one step done", "uncertain"])("%s", (name) => {
        const good = suggestionNamed(name), today = asOf(dayNamed("two Macs"), momentOf(dayNamed("two Macs")));
        const bad: string[] = [];
        let drawn = 0;
        for (const [what, suggestion] of readAll(good, readSuggestion)) {
            drawn += 1;
            const wrong = trouble(<Popup {...stands} day={today} suggestion={suggestion} {...does} />);
            if (wrong) bad.push(`${what}: ${wrong}`);
        }
        expect(drawn).toBeGreaterThan(20);
        expect(bad).toEqual([]);
    });
});
