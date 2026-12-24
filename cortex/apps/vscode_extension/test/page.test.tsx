// @vitest-environment happy-dom
import { render } from "preact";
import { act } from "preact/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DayView, Quieted, SuggestionView } from "@shared/generated/cortex_schemas";
import { PauseControl } from "@shared/ui/pause";
import views from "../../../../contracts/views.json";
import { APART } from "../src/apart";
import type { Press } from "../src/panel/between";
import { Page } from "../src/panel/page";
import type { Snapshot } from "../src/snapshot";

const DAYS = Object.entries(views.day) as unknown as [string, DayView][];
const SUGGESTIONS = Object.entries(views.suggestion) as unknown as [string, SuggestionView][];
const DAY = views.day["two Macs"] as unknown as DayView;
const PROPOSED = views.suggestion.proposed as unknown as SuggestionView;
const DONE = views.suggestion.done as unknown as SuggestionView;
/** What its buttons are called. */
const DO = String(PROPOSED.main?.label), UNDO = String(DONE.main?.label), WHY = String(PROPOSED.asides?.find((one) => one.act === "why")?.label);

/** The moment the contract is about. */
const NOW = views.day["two Macs"].table.now;
/** What the first line says as long as somebody may want to set a goal. */
const QUESTION = "What are you working on?";

let root: HTMLElement;
let pressed: Press[];
beforeEach(() => {
    root = document.createElement("div");
    document.body.replaceChildren(root);
    pressed = [];
    // The suggestions of the contract have an end, and here it is still to come.
    vi.setSystemTime(NOW);
});
afterEach(() => {
    void act(() => render(null, root));
    vi.useRealTimers();
});

function draw(snapshot: Partial<Snapshot>): void {
    const full: Snapshot = { standing: "up", day: DAY, suggestion: null, ...snapshot };
    void act(() => render(<Page snapshot={full} width={300} onPress={(press) => pressed.push(press)} />, root));
}

const all = (selector: string): HTMLElement[] => [...root.querySelectorAll<HTMLElement>(selector)];
const textOf = (selector: string): string[] => all(selector).map((element) => element.textContent);
const buttons = (): string[] => textOf("button");
function press(label: string): void {
    const button = all("button").find((one) => one.textContent.startsWith(label));
    if (!button) throw new Error(`there is no button "${label}", only ${buttons().join(", ")}`);
    void act(() => button.click());
}
function passes(milliseconds: number): void {
    void act(() => { vi.advanceTimersByTime(milliseconds); });
}
/** One main button at most, and one highlight. */
function isCalm(): void {
    expect(all(".press.main").length).toBeLessThanOrEqual(1);
    expect(all(".press.marked, .now").length).toBeLessThanOrEqual(1);
}

describe("today", () => {
    it.each(DAYS)("in the state '%s'", (_state, day) => {
        draw({ day });
        expect(textOf("h1")).toEqual([day.title]);
        expect(textOf("section .under")).toEqual([day.detail, ...(day.told ?? [])]);
        const quiet = day.quieted?.kind === "quiet" ? [`${day.quieted.title}.`, ...(day.quieted.by_hand ? ["Speak again"] : [])] : [];
        expect(textOf(".foot > .quiet > *")).toEqual(quiet);
        expect(textOf(".rows strong")).toEqual([...(day.begin ? [day.begin] : []), ...(day.pick_up ?? [])].map(({ title }) => title));
        expect(all("svg.day.popup").map((svg) => svg.getAttribute("aria-label"))).toEqual([day.table.spoken]);
        const held = !!day.quieted && day.quieted.kind !== "quiet";
        // Whoever has paused, or is not alone, is not asked for anything. After ten minutes the others are not either, and can still set one.
        expect(all(".goal")).toHaveLength(day.title_is_goal || day.asks ? 1 : 0);
        expect(textOf("button").includes("Set a goal")).toBe(!held && !day.hide_words && !day.title_is_goal && !day.asks);
        // Only in a pause something waits to be pressed.
        expect(textOf(".press.main")).toEqual(day.quieted?.kind === "pause" ? ["Resume"] : []);
        expect([all(".held").length, all(".now").length]).toEqual(held ? [1, 0] : [0, 1]);
        isCalm();
    });

    it("speaks again for whoever has asked for quiet", () => {
        draw({ day: views.day.quiet as unknown as DayView });
        press("Speak again");
        expect(pressed).toEqual([{ type: "pause", act: { kind: "resume" } }]);
    });

    it("asks Cortex to open whatever is picked up, also what a browser could open", () => {
        draw({});
        expect(all("a")).toEqual([]);
        for (const { title } of DAY.pick_up ?? []) press(title);
        expect(pressed).toEqual((DAY.pick_up ?? []).map(({ id }) => ({ type: "pick up", act: { ids: [id] } })));
    });

    it("says why something cannot be picked up, instead of a button", () => {
        const [row, ...others] = DAY.pick_up ?? [];
        if (!row) throw new Error("there is no row");
        draw({ day: { ...DAY, pick_up: [{ ...row, note: "Mac Studio isn’t connected." }, ...others] } });
        expect(textOf("div.line span")).toEqual(["Mac Studio isn’t connected."]);
        expect(buttons()).not.toContain(row.title);
    });

    it.each([[undefined, 0], [0, 0], [1, 1]])("has a list only if there is something in it: %j", (count, lists) => {
        draw({ day: { ...DAY, pick_up: count === undefined ? undefined : (DAY.pick_up ?? []).slice(0, count) } as DayView });
        expect(all(".rows")).toHaveLength(lists);
    });

    describe("once it has ended", () => {
        const ended = views.day["day ended"] as unknown as DayView, set = views.day["tomorrow is set"] as unknown as DayView;
        const offer = `${ended.begin?.title}${ended.begin?.detail}`;

        it("tells what it was like under its line, and offers where to begin tomorrow", () => {
            draw({ day: ended });
            const order = [...root.querySelectorAll("svg.day, .evening p, .evening button, footer")].map((one) => (one.matches("svg") ? "its line" : one.textContent));
            expect(order).toEqual(["its line", ...(ended.told ?? []), offer, "ResumeOpen Cortex"]);
            expect(all(".evening .main, .evening .marked")).toEqual([]);
        });

        it("asks Cortex for that once, and waits for the answer", () => {
            draw({ day: ended });
            press(offer);
            press(offer);
            expect(pressed).toEqual([{ type: "pick up", act: { ids: [ended.begin?.id], tomorrow: true } }]);
            draw({ day: { ...set, rev: ended.rev + 1 } });
            expect([buttons().includes(offer), textOf(".evening .line > span")]).toEqual([false, [set.begin?.note]]);
        });

        it("can be asked again if nothing has come of it", () => {
            vi.useFakeTimers();
            draw({ day: ended });
            press(offer);
            passes(4_990);
            expect(textOf(".trouble")).toEqual([]);
            press(offer);
            expect(pressed).toHaveLength(1);
            passes(10);
            expect(textOf(".trouble")).toEqual(["Cortex didn’t answer. Tomorrow does not begin there yet."]);
            press(offer);
            expect([pressed.length, textOf(".trouble")]).toEqual([2, []]);
        });

        it.each<[string, Partial<DayView>, number]>([
            ["nothing to tell and nowhere to begin", { told: [], begin: null }, 0], ["nothing is known of either", { told: undefined, begin: undefined }, 0],
            ["only something to tell", { begin: null }, 1], ["only somewhere to begin", { told: [] }, 1],
        ])("has a place for it only if there is something in it: %s", (_what, day, places) => {
            draw({ day: { ...ended, ...day } });
            expect(all(".evening")).toHaveLength(places);
        });
    });

    it("says that nothing has come of a row that was pressed, and sends each one once until then", () => {
        vi.useFakeTimers({ now: NOW });
        draw({});
        const [one, other] = (DAY.pick_up ?? []).map(({ title }) => title);
        press(String(one));
        press(String(one));
        press(String(other));
        expect(pressed).toHaveLength(2);
        // The next minute of the day says nothing about it. What comes of it is a suggestion.
        draw({ day: { ...DAY, rev: DAY.rev + 1 } });
        passes(5_000);
        expect(textOf(".trouble")).toEqual(["Cortex didn’t answer."]);
        press(String(one));
        draw({ suggestion: { ...DONE, ends: null } });
        draw({ suggestion: null });
        passes(5_000);
        expect([pressed.length, textOf(".trouble")]).toEqual([3, []]);
    });

    it("breaks a Chinese title between its words", () => {
        draw({ day: views.day["a Chinese goal"] as unknown as DayView });
        expect(all("h1 wbr").length).toBeGreaterThan(2);
    });

    it("leads to the app", () => {
        draw({});
        press("Open Cortex");
        expect(pressed).toEqual([{ type: "app" }]);
    });
});

/** The first line is the goal, and where one writes it. */
describe("the goal", () => {
    const NEW = "write chapter two", field = (): HTMLInputElement | null => root.querySelector("input");
    /** They write this and hit Return. */
    function writes(words: string): void {
        const input = field();
        if (!input) throw new Error("there is no field");
        input.value = words;
        void act(() => { input.form?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
    }
    const goal = (title: string): DayView => ({ ...DAY, title, title_is_goal: true, rev: DAY.rev + 1 });

    it("is written where it stands, with nothing else on the page meanwhile", () => {
        draw({ suggestion: PROPOSED });
        draw({});
        press(DAY.title);
        expect([field()?.value, all("svg.day, footer, section .under").length]).toEqual([DAY.title, 0]);
        // Not even a suggestion takes the place of what they are writing.
        draw({ suggestion: { ...PROPOSED, rev: PROPOSED.rev + 1 } });
        expect(field()).not.toBeNull();
        writes(`  ${NEW.replace(" ", "   ")} `);
        expect(pressed).toEqual([{ type: "goal", title: NEW }]);
    });

    it("stands there from the press on, and stays when Cortex has it as well", () => {
        vi.useFakeTimers({ now: NOW });
        draw({});
        press(DAY.title);
        writes(NEW);
        expect(textOf("h1")).toEqual([NEW]);
        passes(4_000);
        draw({ day: goal(NEW) });
        passes(4_000);
        expect([textOf("h1"), textOf(".trouble"), field()]).toEqual([[NEW], [], null]);
    });

    it.each([
        ["what are you working on?", views.day["nothing yet"] as unknown as DayView, QUESTION, "The goal is not set."],
        ["set a goal", views.day["no goal"] as unknown as DayView, "Set a goal", "The goal is not set."],
        ["the old one", DAY, DAY.title, "The goal is still the old one."],
    ])("is never lost if nobody answers, after %s", (_what, day, title, still) => {
        vi.useFakeTimers({ now: NOW });
        draw({ day });
        press(title);
        writes(NEW);
        passes(4_990);
        draw({ day: { ...day, rev: day.rev + 1 } });
        expect([textOf("h1"), field()]).toEqual([[NEW], null]);
        passes(10);
        expect([field()?.value, textOf(".trouble")]).toEqual([NEW, [`Cortex didn’t answer. ${still}`]]);
        writes(NEW);
        expect(pressed).toEqual([{ type: "goal", title: NEW }, { type: "goal", title: NEW }]);
    });

    it("is one of those before, or none, or stays as it was", () => {
        draw({});
        press(DAY.title);
        const others = (DAY.recent_goals ?? []).filter((one) => one !== DAY.title);
        expect([textOf(".rows strong"), textOf(".foot button")]).toEqual([others, ["Set the goal", "No goal", "Never mind"]]);
        press("Never mind");
        press(DAY.title);
        writes(DAY.title);
        expect([pressed, field()]).toEqual([[], null]);
        press(DAY.title);
        press("No goal");
        expect(pressed).toEqual([{ type: "goal", title: "" }]);
        expect(textOf("h1")).toEqual([QUESTION]);
    });
});

describe("a pause", () => {
    const paused = (rev: number): DayView => ({ ...views.day.paused, rev }) as unknown as DayView;
    const running = (rev: number): DayView => ({ ...DAY, rev });
    const isOff = (label: string): boolean => all("button").some((one) => one.textContent === label && one.hasAttribute("disabled"));
    const ANSWERS = ["15 min", "1 hour", "Today", "Until I say", "Never mind"];
    const CLOSED = ["Pause", "Open Cortex"];
    const foot = (): string[] => textOf("footer button");

    it("is for a time, or until somebody says so", () => {
        draw({});
        press("Pause");
        expect([pressed, foot()]).toEqual([[], ANSWERS]);
        press("1 hour");
        expect(pressed).toEqual([{ type: "pause", act: { kind: "pause", minutes: 60 } }]);
        expect(isOff("Pausing…")).toBe(true);
    });

    it("can be ended", () => {
        draw({ day: paused(1) });
        press("Resume");
        expect(pressed).toEqual([{ type: "pause", act: { kind: "resume" } }]);
        expect(isOff("Resume")).toBe(true);
    });

    it("can be asked for again after it has ended by itself", () => {
        vi.useFakeTimers();
        draw({ day: running(1) });
        press("Pause");
        press("15 min");
        draw({ day: paused(2) });
        expect(foot()).toEqual(["Resume", "Open Cortex"]);
        passes(15 * 60_000);
        draw({ day: running(3) });
        expect([foot(), isOff("Pause")]).toEqual([CLOSED, false]);
        press("Pause");
        press("15 min");
        expect(pressed).toHaveLength(2);
    });

    it("can be asked for again if nothing has come of it", () => {
        vi.useFakeTimers();
        draw({ day: running(1) });
        press("Pause");
        press("15 min");
        // The next minute of the day was on its way already. That is no answer.
        draw({ day: running(2), suggestion: { ...PROPOSED, ends: null } });
        expect(isOff("Pausing…")).toBe(true);
        passes(10_000);
        expect([foot(), isOff("Pause"), textOf("footer .trouble")]).toEqual([CLOSED, false, ["Cortex didn’t answer. It is not paused."]]);
    });

    it("says that it has not ended if nobody has answered", () => {
        vi.useFakeTimers();
        draw({ day: paused(1) });
        press("Resume");
        passes(5_000);
        expect([isOff("Resume"), textOf("footer .trouble")]).toEqual([false, ["Cortex didn’t answer. It has not resumed."]]);
        press("Resume");
        expect([pressed.length, textOf("footer .trouble")]).toEqual([2, []]);
    });

    it("may be thought about while the minutes pass and a suggestion comes", () => {
        draw({ day: running(1) });
        press("Pause");
        draw({ day: running(2) });
        draw({ day: running(2), suggestion: PROPOSED });
        expect(foot()).toEqual(ANSWERS);
        press("Never mind");
        expect([foot(), pressed]).toEqual([CLOSED, []]);
    });

    it.each<[string, () => void]>([
        ["Cortex was paused from somewhere else meanwhile", () => draw({ day: paused(2) })],
        ["the line to Cortex was broken meanwhile", () => draw({ standing: "down", day: null })],
        ["Cortex was starting anew meanwhile", () => draw({ standing: "up", day: null })],
    ])("is not asked about again by itself, and the keyboard is left alone, if %s", (_what, happens) => {
        const elsewhere = document.createElement("textarea");
        document.body.append(elsewhere);
        draw({ day: running(1) });
        press("Pause");
        elsewhere.focus();
        happens();
        draw({ day: running(3) });
        expect([foot(), document.activeElement]).toEqual([CLOSED, elsewhere]);
    });
});

/** Every page of Cortex has this one. Not all of them begin anew when a pause begins or ends. */
describe("the control for a pause", () => {
    const paused: Quieted = { kind: "pause", title: "Paused until 16:32" };
    const control = (quieted: Quieted | null, open = false): void => {
        void act(() => render(<PauseControl quieted={quieted} open={open} onOpen={(now) => control(quieted, now)} onPause={(act): undefined => { pressed.push({ type: "pause", act }); }} />, root));
    };

    it.each([["15 min", { kind: "pause", minutes: 15 }], ["1 hour", { kind: "pause", minutes: 60 }], ["Today", { kind: "day" }], ["Until I say", { kind: "pause" }]])(
        "asks for how long, and '%s' means that", (answer, act) => {
            vi.useFakeTimers();
            control(null, true);
            expect([buttons(), all(".main"), vi.getTimerCount()]).toEqual([["15 min", "1 hour", "Today", "Until I say", "Never mind"], [], 0]);
            expect(all(".press")).toHaveLength(5);
            press(answer);
            expect(pressed).toEqual([{ type: "pause", act }]);
        });

    it("works again after a pause has ended by itself", () => {
        vi.useFakeTimers();
        control(null, true);
        press("15 min");
        control(paused);
        passes(15 * 60_000);
        control(null);
        expect([buttons(), all("[disabled]")]).toEqual([["Pause"], []]);
    });

    it("can be pressed again if nobody has answered, and not before that", () => {
        vi.useFakeTimers();
        control(paused);
        expect([all(".press").length, all(".main").length]).toEqual([1, 0]);
        press("Resume");
        passes(4_000);
        press("Resume");
        expect(pressed).toHaveLength(1);
        passes(2_000);
        press("Resume");
        expect(pressed).toHaveLength(2);
        control(null);
        expect(vi.getTimerCount()).toBe(1);
        void act(() => render(null, root));
        expect(vi.getTimerCount()).toBe(0);
    });

    it("is thought better of with the Escape key, and with no other", () => {
        control(null);
        expect([all(".press").length, all(".main").length, all("[disabled]").length]).toEqual([1, 0, 0]);
        press("Pause");
        const strike = (key: string): boolean => {
            const struck = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
            void act(() => { all("button")[0]?.dispatchEvent(struck); });
            return struck.defaultPrevented;
        };
        expect([strike("a"), buttons().length]).toEqual([false, 5]);
        // The window around it must not take this for something of its own.
        expect([strike("Escape"), buttons(), pressed]).toEqual([true, ["Pause"], []]);
    });

    it("gives the keyboard to its answers once, if it was pressed for them, and not if they are there by themselves", () => {
        const elsewhere = document.createElement("textarea");
        document.body.append(elsewhere);
        elsewhere.focus();
        control(null, true);
        expect(document.activeElement).toBe(elsewhere);
        control(null);
        press("Pause");
        expect(document.activeElement?.textContent).toBe("15 min");
        // Then they go on typing, and the next minute of the day arrives.
        elsewhere.focus();
        control(null, true);
        expect(document.activeElement).toBe(elsewhere);
    });
});

describe("the suggestion", () => {
    it.each(SUGGESTIONS)("in the state '%s'", (_state, suggestion) => {
        draw({ suggestion });
        expect([textOf("h1"), textOf(".title")]).toEqual([["Cortex suggests"], [suggestion.title]]);
        expect(textOf(".stops strong")).toEqual((suggestion.steps ?? []).map(({ text }) => text));
        expect(textOf(".stops span")).toEqual((suggestion.steps ?? []).map(({ where }) => where));
        // Those who listen hear how a step stands where only its ring shows it. Everything else its own words say.
        const heard = { done: ", done", working: ", in progress" } as Partial<Record<string, string>>;
        expect(textOf(".stops li")).toEqual((suggestion.steps ?? []).map(({ text, where, state }) => `${text}${where}${heard[state] ?? ""}`));
        expect(buttons()).toEqual([
            ...(suggestion.main ? [suggestion.main.label] : []), ...(suggestion.asides ?? []).map(({ label }) => label), "Pause", "Open Cortex",
        ]);
        // The marker for now is not in the same view as what can still be taken back.
        expect(all("svg.day")).toEqual([]);
        isCalm();
    });

    it.each([["Take ten minutes", "do"], ["Breathe for five", "breathe"], ["Not now", "not_now"]])("may be a break, with three answers: %s", (label, answer) => {
        const suggestion = views.suggestion["a break"] as unknown as SuggestionView;
        draw({ suggestion });
        press(label);
        expect(pressed).toEqual([{ type: "suggestion", rev: suggestion.rev, act: { id: suggestion.id, act: answer, manifest_sha256: null, step_ids: [] } }]);
    });

    it("can be asked about, which sends the press and nothing else", () => {
        const suggestion = views.suggestion["Claude can be asked"] as unknown as SuggestionView;
        draw({ suggestion });
        press("Ask Claude");
        const { id, rev, manifest_sha256, step_ids } = suggestion;
        expect(pressed).toEqual([{ type: "suggestion", rev, act: { id, act: "ask", manifest_sha256, step_ids } }]);
    });

    it("is agreed to with exactly what was on the screen", () => {
        draw({ suggestion: PROPOSED });
        press(DO);
        const { id, rev, manifest_sha256, step_ids } = PROPOSED;
        expect(pressed).toEqual([{ type: "suggestion", rev, act: { id, act: "do", manifest_sha256, step_ids } }]);
    });

    it("can be taken back", () => {
        draw({ suggestion: DONE });
        press(UNDO);
        expect(pressed).toMatchObject([{ type: "suggestion", act: { act: "undo" } }]);
    });

    it("tells its reasons here, without asking anybody", () => {
        draw({ suggestion: PROPOSED });
        expect(all(".facts")).toEqual([]);
        press(WHY);
        expect(textOf(".facts li")).toEqual(PROPOSED.why);
        expect(pressed).toEqual([]);
    });

    it("does not count a press or an opened reason for the next one", () => {
        draw({ suggestion: PROPOSED });
        press(WHY);
        press(DO);
        draw({ suggestion: { ...PROPOSED, id: "int_next" } });
        expect(all(".facts")).toEqual([]);
        press(DO);
        expect(pressed).toMatchObject([{ act: { id: PROPOSED.id } }, { act: { id: "int_next" } }]);
    });
});

it("shows what Cortex has made for others to see while somebody is looking, and nothing it knew before, nor the suggestion", () => {
    const shared = views.day["screen shared"] as unknown as DayView;
    draw({ suggestion: PROPOSED });
    draw({ day: shared, suggestion: PROPOSED });
    // The numbers are the hours, and what is in the picture for those who listen.
    expect(textOf("h1, p, button")).toEqual([shared.title, shared.detail, "Pause", "Open Cortex"]);
    expect(root.innerHTML).not.toContain(PROPOSED.title);
    for (const { title } of DAY.pick_up ?? []) expect(root.innerHTML).not.toContain(title);
});

describe("while Cortex cannot be heard", () => {
    it.each(Object.entries(APART))("and is %s", (standing, { title, text, button }) => {
        draw({ standing: standing as keyof typeof APART, day: null });
        expect([textOf("h1"), textOf(".under"), buttons()]).toEqual([[title], [text], button ? [button] : []]);
        expect(root.querySelector("[role=status]")).not.toBeNull();
        if (button) press(button);
        expect(pressed).toEqual(button ? [{ type: "app" }] : []);
    });

    it("draws nothing before it was looked for", () => {
        draw({ standing: "looking", day: null });
        expect(root.innerHTML).toBe("");
    });
});
