import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DayView } from "../../between/snapshot";
import { JUST_NOW_MS } from "@shared/ui/once";
import { dayNamed, DAYS, DO, FILE_ROW, GOAL, momentOf, QUESTION, quietOf, suggestionNamed, SUGGESTIONS, topOf } from "../support/documents";
import { Ours, SITES } from "../support/page";

let page: Ours;
afterEach(() => { page.close(); });

async function open(day: string | null = "two Macs", change = {}): Promise<void> {
    page = new Ours(day ?? undefined);
    if (day) await page.day(day, change);
    await page.stands();
    await page.run("popup");
}
const under = () => [...document.querySelectorAll("section .under:not(.trouble)")].map(({ textContent }) => textContent);
/** Until when Cortex says nothing, and what can be pressed about that. */
const quiet = () => [...document.querySelectorAll(".foot > .quiet > *")].map(({ textContent }) => textContent);
/** What is said about presses that nobody has answered. */
const trouble = () => [...document.querySelectorAll(".trouble")].map(({ textContent }) => textContent);

describe("the popup", () => {
    it("asks nobody what to draw, and says of which build it is", async () => {
        await open();
        expect(page.chrome.told).toEqual([{ type: "look", build: BUILD }]);
        expect(page.title).toBe(GOAL);
    });

    it.each(Object.keys(DAYS))("draws the day: %s", async (name) => {
        await open(name);
        const { told = [], quieted, table } = dayNamed(name), [title, line] = topOf(name);
        expect(page.title).toBe(title);
        expect([under(), quiet()]).toEqual([[line, ...told], quietOf(name)]);
        expect(document.querySelector("svg[role=img]")?.getAttribute("aria-label")).toBe(table.spoken);
        expect(page.buttons).toContain("Open Cortex");
        // Only in a pause something waits to be pressed.
        expect(document.querySelectorAll(".press.main")).toHaveLength(quieted?.kind === "pause" ? 1 : 0);
        expect(page.parted).toBe(quieted?.kind === "pause" || quieted?.kind === "day");
    });

    it("follows what changes", async () => {
        await open();
        await page.day("paused");
        expect(page.title).toBe("Paused until 16:32.");
        expect(page.buttons).toEqual(["Open Cortex", FILE_ROW, "Resume", "Quit Cortex"]);
    });

    it("speaks again for whoever has asked for quiet, and says so if nobody has heard it", async () => {
        await open();
        await page.day("quiet");
        await page.passes(50);
        const [until = "", speak = ""] = quietOf("quiet");
        expect([quiet(), page.news]).toEqual([[until, speak], until]);
        await page.press(speak);
        expect([page.told, page.button(speak).disabled]).toEqual([[{ type: "pause", act: { kind: "resume" } }], true]);
        await page.passes(5_100);
        const lost = "Cortex didn’t answer. It is still quiet.";
        expect([quiet(), page.news, page.button(speak).disabled]).toEqual([[lost, speak], lost, false]);
        await page.press(speak);
        await page.day("two Macs");
        expect(quiet()).toEqual([]);
    });

    it("takes a double click for one press, although an answer stands there by then", async () => {
        await open();
        await page.passes(JUST_NOW_MS);
        const click = async (name: string, detail: number) => {
            page.button(name).dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail }));
            await page.settle();
        };
        await click("Pause", 1);
        await click("15 min", 2);
        expect([page.buttons.includes("15 min"), page.told]).toEqual([true, []]);
        // Somebody may have told the system that their double clicks take long. Then it still counts to two when they have read the answers.
        await page.passes(JUST_NOW_MS);
        await click("15 min", 2);
        expect(page.told).toEqual([{ type: "pause", act: { kind: "pause", minutes: 15 } }]);
    });

    /** Whether the browser may do what this key does there. */
    const hit = (name: string, key: string, at: number, repeat = false) => {
        const event = new KeyboardEvent("keydown", { key, repeat, bubbles: true, cancelable: true });
        Object.defineProperty(event, "timeStamp", { value: at });
        return page.button(name).dispatchEvent(event);
    };

    it.each([["Return hit twice", "Enter", false, 300, false], ["Space hit twice", " ", false, 300, false], ["Return held down", "Enter", true, 900, false], ["Return, and later once more", "Enter", false, 500, true]] as const)(
        "knows one press of a key from two: %s", async (_, key, repeat, after, counts) => {
            await open();
            expect(hit("Pause", key, 1_000)).toBe(true);
            await page.press("Pause");
            expect(hit("15 min", key, 1_000 + after, repeat)).toBe(counts);
        });

    it("lets whoever goes on to another answer be as quick as they like", async () => {
        await open();
        hit("Pause", "Enter", 1_000);
        await page.press("Pause");
        expect(hit("15 min", "Tab", 1_100)).toBe(true);
        expect(hit("1 hour", "Enter", 1_200)).toBe(true);
        expect(hit("1 hour", "Enter", 1_300)).toBe(false);
    });

    it("shows two things to carry on with at most, each with the way it takes", async () => {
        await open();
        expect(document.querySelectorAll(".rows li")).toHaveLength(2);
        expect(document.querySelector<HTMLAnchorElement>(".rows a")?.href).toMatch(/^https:/);
        await page.press(FILE_ROW);
        expect(page.told).toEqual([{ type: "pick up", act: { ids: ["file"] } }]);
    });

    it("sends a thing to carry on with once until somebody has answered, and says so if nobody does", async () => {
        await open();
        await page.press(FILE_ROW, FILE_ROW);
        expect(page.told).toHaveLength(1);
        // The day goes on meanwhile. What comes of the press is a suggestion.
        await page.day("two Macs", { rev: 1e6 });
        await page.passes(5_000);
        expect([trouble(), page.news]).toEqual([["Cortex didn’t answer."], "Cortex didn’t answer."]);
        await page.press(FILE_ROW);
        expect([page.told.length, trouble()]).toEqual([2, []]);
        await page.suggests("done", { ends: null });
        await page.suggests(null);
        await page.passes(10_000);
        expect(trouble()).toEqual([]);
        await page.press(FILE_ROW);
        expect(page.told).toHaveLength(3);
    });

    it("has no timer and no word to say while nothing happens", async () => {
        await open();
        await page.passes(100);
        const { length } = page.chrome.told;
        expect(vi.getTimerCount()).toBe(0);
        await page.passes(3_600_000);
        expect(page.chrome.told).toHaveLength(length);
    });

    it("has the extension loaded anew if there is no worker to hear it, once", async () => {
        page = new Ours();
        page.heard = false;
        await page.run("popup");
        await page.run("popup");
        expect(page.chrome.reloads).toBe(1);
    });
});

describe("before anybody knows whether Cortex is there", () => {
    it.each(["two Macs", "day ended", "screen shared"])("there is the line, and nothing to read or to press: %s", async (name) => {
        page = new Ours(name);
        await page.day(name);
        await page.run("popup");
        // The hours are nobody's secret, and neither is that Cortex has spoken.
        expect([page.title, page.buttons, page.text.replace(document.querySelector("svg[role=img]")?.textContent ?? "?", "")]).toEqual(["Your day", [], "CortexYour day"]);
        expect(document.querySelectorAll("svg[role=img]")).toHaveLength(1);
        await page.stands({ link: "unknown", hide_words: true, stay: { until: "", ends: null } });
        expect([page.buttons, under()]).toEqual([[], []]);
    });
});

describe("while somebody else looks on", () => {
    const own = dayNamed("two Macs");
    const isSilent = () => {
        for (const word of [own.title, own.detail ?? "?", ...(own.pick_up ?? []).map(({ title }) => title)]) expect(page.text).not.toContain(word);
        expect([...document.querySelectorAll("svg text")].map(({ textContent }) => textContent)).toEqual((own.table.ticks ?? []).map(({ label }) => label));
        expect(document.querySelector(".day .under")?.getAttribute("d")).toBe("");
        expect(page.buttons).toEqual(["Open Cortex", "Pause"]);
    };

    it("the day has nothing private in it, says why, and is drawn like any other", async () => {
        const { title, detail, table } = dayNamed("screen shared");
        await open("screen shared");
        await page.stands({ hide_words: true });
        expect([page.title, under()]).toEqual([title, [detail]]);
        expect(document.querySelector("svg[role=img]")?.getAttribute("aria-label")).toBe(table.spoken);
        isSilent();
        // The suggestion is not for them, whoever may still have it.
        await page.suggests("proposed", { ends: null });
        expect(page.title).toBe(title);
        await page.day("two Macs", { rev: 1e6 });
        await page.stands({ hide_words: false });
        expect(page.title).toBe(suggestionNamed("proposed").title);
    });

    it("the words of the day before that are left out, if the new one could not be written", async () => {
        await open();
        await page.stands({ hide_words: true });
        expect([page.title, under()]).toEqual(["Your day", []]);
        expect(document.querySelector("svg[role=img]")?.getAttribute("aria-label")).not.toContain("MacBook");
        isSilent();
        await page.suggests("proposed", { ends: null });
        expect(page.text).not.toContain(suggestionNamed("proposed").title);
    });
});

describe("the evening", () => {
    const { begin, told = [] } = dayNamed("day ended"), OFFER = `${begin?.title}${begin?.detail}`, NOTE = `${begin?.title}${dayNamed("tomorrow is set").begin?.note}`;
    const evening = () => [...document.querySelectorAll(".evening > p, .evening .line")].map(({ textContent }) => textContent);

    it("tells under the line what the day was like, and offers where tomorrow could begin", async () => {
        await open("day ended");
        expect(evening()).toEqual([...told, OFFER]);
        expect([...document.querySelectorAll("svg.day, .evening, footer")].map(({ tagName }) => tagName)).toEqual(["svg", "SECTION", "FOOTER"]);
        expect(document.querySelectorAll(".evening .main, .evening .marked")).toHaveLength(0);
        expect(page.buttons).toEqual(["Open Cortex", OFFER, "Resume", "Quit Cortex"]);
    });

    it("asks Cortex for that once, waits, and says what has come of it in the same place", async () => {
        await open("day ended");
        await page.press(OFFER);
        const asked = [{ type: "pick up", act: { ids: [begin?.id], tomorrow: true } }];
        expect(page.told).toEqual(asked);
        // The day comes once more for another reason. That is no answer.
        await page.day("day ended", { rev: 1e6 });
        await page.press(OFFER);
        expect(page.told).toEqual(asked);
        await page.day("tomorrow is set", { rev: 1e6 + 1 });
        expect(evening()).toEqual([...told, NOTE]);
        expect(page.buttons).not.toContain(OFFER);
    });

    it("can be asked again after five seconds if nobody has answered", async () => {
        await open("day ended");
        await page.press(OFFER);
        await page.passes(4_900);
        expect(trouble()).toEqual([]);
        await page.passes(200);
        const lost = "Cortex didn’t answer. Tomorrow does not begin there yet.";
        expect([trouble(), page.news]).toEqual([[lost], lost]);
        await page.press(OFFER);
        expect([page.told.length, trouble()]).toEqual([2, []]);
    });

    it.each<[string, Partial<DayView>, readonly string[]]>([
        ["only something to tell", { begin: null }, told], ["only somewhere to begin", { told: [] }, [OFFER]], ["neither", { told: [], begin: null }, []],
    ])("has room only for what there is: %s", async (_, change, lines) => {
        await open("day ended", change);
        expect(evening()).toEqual(lines);
        expect(document.querySelectorAll(".evening")).toHaveLength(lines.length > 0 ? 1 : 0);
    });

    it("gives way to a suggestion, and is not there without Cortex", async () => {
        await open("day ended");
        await page.suggests("done", { ends: null });
        expect(evening()).toEqual([]);
        await page.stands({ suggestion: null, link: "down" });
        expect(evening()).toEqual([]);
    });
});

describe("pausing", () => {
    it.each([["15 min", { kind: "pause", minutes: 15 }], ["1 hour", { kind: "pause", minutes: 60 }], ["Today", { kind: "day" }], ["Until I say", { kind: "pause" }]])("%s", async (answer, act) => {
        await open();
        await page.press("Pause", answer);
        expect(page.told).toEqual([{ type: "pause", act }]);
        expect(page.button("Pausing…").disabled).toBe(true);
        await page.day("paused", { rev: 1e6 });
        await page.press("Resume");
        expect(page.told.at(-1)).toEqual({ type: "pause", act: { kind: "resume" } });
    });

    it("is one question at a time, in one row", async () => {
        await open();
        await page.press("Pause");
        expect(page.buttons).toEqual(["Open Cortex", GOAL, FILE_ROW, "15 min", "1 hour", "Today", "Until I say", "Never mind"]);
        await page.press("Never mind", "Stay on this");
        expect(page.buttons.slice(-4)).toEqual(["25 min", "50 min", "Until I say", "Never mind"]);
        expect(page.buttons).not.toContain("Pause");
    });

    it("can be thought better of", async () => {
        await open();
        await page.press("Pause", "Never mind");
        await page.press("Pause");
        await page.key("Escape");
        expect(page.buttons).toContain("Pause");
        expect(page.told).toEqual([]);
    });

    it("can be pressed again after five seconds if nobody has answered", async () => {
        await open();
        await page.press("Pause", "15 min");
        await page.passes(4_900);
        expect([page.button("Pausing…").disabled, trouble()]).toEqual([true, []]);
        await page.passes(200);
        expect([page.button("Pause").disabled, trouble(), page.news]).toEqual([false, ["Cortex didn’t answer. It is not paused."], "Cortex didn’t answer. It is not paused."]);
        // While somebody chooses once more, nothing is said about the last time.
        await page.press("Pause");
        expect(trouble()).toEqual([]);
        // And if it is paused after all, nothing has gone wrong.
        await page.press("Never mind");
        await page.day("paused", { rev: 1e6 });
        await page.passes(50);
        expect([trouble(), page.news]).toEqual([[], "Paused until 16:32."]);
    });

    it.each<[string, string, readonly string[], string]>([
        ["Cortex didn’t answer. The day goes on.", "two Macs", ["Pause", "Today"], "Pause"], ["Cortex didn’t answer. It has not resumed.", "paused", ["Resume"], "Resume"],
    ])("says at once what is still so if there is nobody to hear it: %s", async (says, day, presses, button) => {
        await open(day);
        page.heard = false;
        await page.press(...presses);
        await page.passes(50);
        expect([page.button(button).disabled, trouble(), page.news]).toEqual([false, [says], says]);
    });

    it("that was ended from somewhere else at once is over, and nobody waits for it any more", async () => {
        await open();
        await page.press("Pause", "15 min");
        await page.day("paused", { rev: 1e6 });
        await page.day("two Macs", { rev: 1e6 + 1 });
        expect(page.button("Pause").disabled).toBe(false);
        expect(page.buttons).not.toContain("Pausing…");
    });

    it("offers to quit, and only then", async () => {
        await open();
        expect(page.buttons).not.toContain("Quit Cortex");
        await page.day("paused");
        await page.press("Quit Cortex");
        expect(page.told).toEqual([{ type: "stop" }]);
    });
});

describe("a question that somebody has left open", () => {
    it.each<[string, readonly string[], string]>([["how long to pause", ["Pause"], "15 min"], ["how long to stay", ["Stay on this"], "25 min"], ["what the goal is", [GOAL], "Set the goal"]])(
        "does not come back by itself after a pause from somewhere else, or when Cortex was gone: %s", async (_, presses, answer) => {
            await open();
            for (const [there, back] of [
                [() => page.day("paused", { rev: 1e6 }), () => page.day("two Macs", { rev: 1e6 + 1 })],
                [() => page.day("screen shared", { rev: 1e6 + 2 }), () => page.day("two Macs", { rev: 1e6 + 3 })],
                [() => page.stands({ link: "down" }), () => page.stands({ link: "up" })],
            ] as const) {
                await page.press(...presses);
                expect(page.buttons).toContain(answer);
                await there();
                expect(page.buttons).not.toContain(answer);
                await back();
                expect([page.buttons.includes(answer), page.buttons.includes("Pause"), page.title]).toEqual([false, true, GOAL]);
            }
        });
});

describe("a suggestion", () => {
    it.each(Object.keys(SUGGESTIONS))("is drawn: %s", async (name) => {
        await open();
        const suggestion = suggestionNamed(name);
        await page.suggests(name, { ends: null });
        expect(page.title).toBe(suggestion.title);
        for (const label of [suggestion.main?.label, ...(suggestion.asides ?? []).map((choice) => choice.label)]) if (label) expect(page.buttons).toContain(label);
        // Those who listen hear how a step stands where only its ring shows it. Everything else its own words say.
        const heard: Partial<Record<string, string>> = { done: ", done", working: ", in progress" };
        const steps = (suggestion.steps ?? []).map(({ text, where, state }) => `${text}${where}${heard[state] ?? ""}`);
        expect([...document.querySelectorAll(".stops > li")].map(({ textContent }) => textContent)).toEqual(steps);
    });

    it("is agreed to with exactly what was on the screen", async () => {
        await open();
        await page.suggests("proposed", { ends: null });
        const { id, rev, manifest_sha256, step_ids } = suggestionNamed("proposed");
        await page.press(DO);
        expect(page.told).toEqual([{ type: "suggestion", act: { id, rev, act: "do", manifest_sha256, step_ids } }]);
        // Whoever turns away from it need not wait for anybody.
        expect([page.button(DO).disabled, page.button("Not now").disabled, page.button("Why this?").disabled]).toEqual([true, false, false]);
        await page.press(DO);
        expect([page.told.length, trouble()]).toEqual([1, []]);
        // Nobody has answered. The same press can be made again, and Cortex can tell that it is the same.
        await page.passes(5_100);
        expect([trouble(), page.news]).toEqual([["Cortex didn’t answer."], "Cortex didn’t answer."]);
        await page.press(DO);
        expect([page.told[1], trouble()]).toEqual([page.told[0], []]);
    });

    it.each([["while nobody has answered", 0], ["after nobody has answered", 5_100]])("that was agreed to is only put away by \"Not now\", %s, and what comes of it is shown", async (_, waits) => {
        await open();
        await page.suggests("proposed", { ends: null });
        await page.press(DO);
        await page.passes(waits);
        await page.press("Not now");
        // To turn it down now would only take away the suggestion that has the Undo for it.
        expect([page.title, page.told.length]).toEqual([GOAL, 1]);
        await page.suggests("working", { rev: 1e6 });
        expect(page.title).toBe(GOAL);
        await page.suggests("done", { ends: null, rev: 1e6 + 1 });
        expect([page.title, page.buttons.includes("Undo both")]).toEqual([suggestionNamed("done").title, true]);
    });

    it("goes as soon as somebody has turned it down, and does not come back", async () => {
        await open();
        await page.suggests("proposed", { ends: null });
        await page.press("Not now");
        expect([page.title, page.told.map((one) => (one.type === "suggestion" ? one.act.act : one.type))]).toEqual([GOAL, ["not_now"]]);
        // The next minute of it was on its way already.
        await page.suggests("proposed", { ends: null, rev: 1e6 });
        expect(page.title).toBe(GOAL);
    });

    it("is read to those who listen when it comes and when something has come of it, and not once a minute", async () => {
        await open();
        const { title, text } = suggestionNamed("proposed"), done = suggestionNamed("done");
        await page.suggests("proposed", { ends: null });
        await page.passes(50);
        expect(page.news).toBe(`Cortex suggests: ${title} ${text}`);
        await page.suggests("done", { ends: null, rev: 1e6 });
        await page.passes(50);
        expect(page.news).toBe(`${done.title} ${done.text}`);
        const region = document.querySelector("body > [role=status]"), read = vi.fn();
        if (region) new MutationObserver(read).observe(region, { childList: true, characterData: true, subtree: true });
        await page.suggests("done", { ends: null, rev: 1e6 + 1, note: "for three more minutes" });
        await page.passes(50);
        expect([page.text.includes("for three more minutes"), read.mock.calls]).toEqual([true, []]);
    });

    it.each<[string, string]>([["Take ten minutes", "do"], ["Breathe for five", "breathe"], ["Not now", "not_now"]])("of a break has three answers: %s", async (label, act) => {
        await open();
        await page.suggests("a break", { ends: null });
        const { id, rev } = suggestionNamed("a break");
        await page.press(label);
        expect(page.told).toEqual([{ type: "suggestion", act: { id, rev, act, manifest_sha256: null, step_ids: [] } }]);
    });

    it("can be asked about, and shows nothing here of what Claude would get", async () => {
        await open();
        await page.suggests("Claude can be asked", { ends: null });
        const { id, rev, manifest_sha256, step_ids } = suggestionNamed("Claude can be asked");
        const before = page.text, still = () => ["Ask Claude", "Open it", "Not now"].map((name) => page.button(name).disabled);
        await page.press("Ask Claude");
        expect(page.told).toEqual([{ type: "suggestion", act: { id, rev, act: "ask", manifest_sha256, step_ids } }]);
        expect([page.text, still()]).toEqual([before, [true, true, false]]);
        await page.suggests("Claude can be asked", { ends: null, rev: 1e6 });
        expect([page.text, still()]).toEqual([before, [false, false, false]]);
    });

    it("that Claude was asked about can still be turned down, and Cortex is told", async () => {
        await open();
        await page.suggests("Claude can be asked", { ends: null });
        await page.press("Ask Claude");
        await page.press("Not now");
        expect([page.title, page.told.map((one) => (one.type === "suggestion" ? one.act.act : one.type))]).toEqual([GOAL, ["ask", "not_now"]]);
        // What came of the question brings nothing back.
        await page.suggests("Claude can be asked", { ends: null, rev: 1e6 });
        expect(page.title).toBe(GOAL);
    });

    it("says why without asking anybody", async () => {
        await open();
        await page.suggests("proposed", { ends: null });
        const [reason = "?"] = suggestionNamed("proposed").why ?? [];
        expect(page.text).not.toContain(reason);
        await page.press("Why this?");
        expect(page.text).toContain(reason);
        expect(page.button("Why this?").getAttribute("aria-expanded")).toBe("true");
        expect(page.told).toEqual([]);
    });

    it("is put away when its time is over, although nobody says so", async () => {
        await open();
        const { ends } = suggestionNamed("proposed");
        await page.suggests("proposed");
        await page.day("two Macs", { rev: 1e6 });
        // What was read to those who listen has gone from there by then.
        await page.passes(11_000);
        expect(vi.getTimerCount()).toBe(1);
        await page.passes((ends ?? 0) - Date.now() - 100);
        expect(page.title).toBe(suggestionNamed("proposed").title);
        await page.passes(200);
        expect(page.title).toBe(GOAL);
        await page.passes(100);
        expect(vi.getTimerCount()).toBe(0);
    });

    it("that takes the place of another one does not begin with its reasons", async () => {
        await open();
        await page.suggests("proposed", { ends: null });
        await page.press("Why this?");
        const { why: [reason = "?"] = [] } = suggestionNamed("proposed");
        await page.suggests("proposed", { ends: null, rev: 1e6 });
        expect(page.text).toContain(reason);
        await page.suggests("proposed", { ends: null, rev: 1e6 + 1, id: "int_another" });
        expect(page.text).not.toContain(reason);
    });

    it("has one button that stands out, or none", async () => {
        await open();
        const loud = () => document.querySelectorAll(".press.main, .press.marked").length;
        for (const [index, name] of Object.keys(SUGGESTIONS).entries()) {
            await page.suggests(name, { ends: null, rev: 1e6 + index });
            const { main } = suggestionNamed(name);
            expect([name, loud()]).toEqual([name, main ? 1 : 0]);
        }
        await page.suggests(null);
        expect(loud()).toBe(0);
    });
});

const STAYING = { stay: { until: "16:20", ends: momentOf(dayNamed("two Macs")) + 52 * 60_000 }, waiting: "Eleven sites wait until 16:20." };

describe("staying on something", () => {
    it.each([["25 min", 25], ["50 min", 50], ["Until I say", 0]])("%s", async (answer, minutes) => {
        await open();
        await page.press("Stay on this");
        expect(under()).toEqual(["Eleven sites will wait."]);
        await page.press(answer);
        expect(page.told).toEqual([{ type: "stay", minutes }]);
    });

    it.each(Object.keys(DAYS).filter((name) => dayNamed(name).title_is_goal))("is offered where there is a goal to stay on: %s", async (name) => {
        await open(name);
        expect(page.buttons).toContain("Stay on this");
    });

    it.each([...Object.keys(DAYS).filter((name) => !dayNamed(name).title_is_goal), null])("is not offered where there is none: %s", async (name) => {
        await open(name);
        expect(page.buttons).not.toContain("Stay on this");
    });

    it("says so in one line, and ends with one press", async () => {
        await open();
        await page.stands(STAYING);
        const drawn = () => document.querySelector(".day .until")?.textContent ?? null;
        expect([under(), page.buttons.includes("Stay on this"), drawn()]).toEqual([["Eleven sites wait until 16:20."], false, "16:20"]);
        await page.press("Let them through");
        expect(page.told).toEqual([{ type: "stay", minutes: null }]);
        await page.stands({ stay: null, waiting: "Eleven sites will wait." });
        expect([under(), drawn()]).toEqual([[dayNamed("two Macs").detail], null]);
    });

    it.each<[string, () => Promise<void>, number]>([
        ["Cortex is not there", () => page.stands({ link: "down" }), 2], ["Cortex did not let the browser in", () => page.stands({ link: "refused" }), 2],
        ["there is a suggestion", () => page.suggests("proposed", { ends: null }), 1], ["there is only quiet", () => page.day("quiet"), 1],
        ["somebody else looks on", () => page.day("screen shared"), 1],
    ])("is always shown together with the way to end it: %s", async (_, happens, lines) => {
        await open();
        await page.stands(STAYING);
        await happens();
        expect(under()).toHaveLength(lines);
        expect(under().at(-1)).toBe("Eleven sites wait until 16:20.");
        await page.press("Let them through");
        expect(page.told).toEqual([{ type: "stay", minutes: null }]);
    });

    it.each<[string, () => Promise<void>, string]>([
        ["Cortex is paused from somewhere else", () => page.day("paused"), "Resume"], ["Cortex goes", () => page.stands({ link: "down" }), "Start Cortex"],
        ["the sites wait already", () => page.stands(STAYING), "Let them through"],
    ])("is no longer a question when %s", async (_, happens, button) => {
        await open();
        await page.press("Stay on this");
        await happens();
        expect(page.buttons).not.toContain("25 min");
        expect(page.buttons).toContain(button);
    });

    it("may be thought about while a suggestion comes", async () => {
        await open();
        await page.press("Stay on this");
        await page.suggests("proposed", { ends: null });
        await page.press("25 min");
        expect(page.told).toEqual([{ type: "stay", minutes: 25 }]);
        expect(page.buttons).not.toContain("Stay on this");
    });
});

describe("which sites wait", () => {
    const names = SITES.map(({ name }) => name);
    const listed = () => [...document.querySelectorAll(".sites button")].map((one) => one.querySelector("strong")?.textContent);

    it.each(["while somebody stays", "before they do"])("is told by name where their number stands, %s", async (when) => {
        await open();
        if (when === "while somebody stays") await page.stands(STAYING);
        else await page.press("Stay on this");
        const [number = ""] = under();
        expect(listed()).toEqual([]);
        await page.press(number ?? "");
        expect(listed()).toEqual(names);
        expect(page.button(number ?? "").getAttribute("aria-expanded")).toBe("true");
        // Nothing else is there to think about.
        expect(document.querySelectorAll("svg[role=img], .rows")).toHaveLength(0);
        expect(page.buttons.filter((label) => label === "Pause" || label === "Let them through")).toEqual([]);
        await page.press("Done");
        expect(listed()).toEqual([]);
        expect(page.buttons).toContain(when === "while somebody stays" ? "Let them through" : "25 min");
    });

    it("can be changed there, and changed back", async () => {
        await open();
        await page.stands(STAYING);
        await page.press("Eleven sites wait until 16:20.", "YouTubewaits");
        expect(page.told).toEqual([{ type: "site", name: "YouTube", waits: false }]);
        await page.stands({ sites: SITES.map((site) => (site.name === "YouTube" ? { ...site, waits: "never" } : site.name === "X" ? { ...site, waits: "once" } : site)), waiting: "Nine sites wait until 16:20." });
        await page.press("YouTubelet through", "Xopen now");
        expect(page.told.slice(1)).toEqual([{ type: "site", name: "YouTube", waits: true }, { type: "site", name: "X", waits: true }]);
    });

    describe("and one more of them", () => {
        const field = () => document.querySelector<HTMLInputElement>(".another input") as HTMLInputElement;
        const lets = async (typed?: string) => {
            if (typed !== undefined) field().value = typed;
            document.querySelector(".another")?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
            await page.settle();
        };
        /** Somebody opens the popup on this page, and the list in it. */
        const on = async (url: string) => {
            page = new Ours();
            page.chrome.window(url);
            await page.day("two Macs");
            await page.stands(STAYING);
            await page.run("popup");
            await page.press("Eleven sites wait until 16:20.");
        };

        it("is the one they are on, if it is none of these", async () => {
            await on("https://www.zhihu.com/question/1");
            expect(field().value).toBe("zhihu.com");
            await lets();
            expect([page.told, field().value, trouble()]).toEqual([[{ type: "another site", address: "zhihu.com" }], "", []]);
            expect(document.activeElement).toBe(field());
        });

        it.each(["https://www.youtube.com/watch?v=1", "chrome://newtab/", "http://localhost:3000/"])("begins with nothing on %s", async (url) => {
            await on(url);
            expect([field().value, field().placeholder]).toEqual(["", "Another site"]);
            await lets();
            expect([page.told, document.activeElement]).toEqual([[], field()]);
        });

        it("can be typed, and stays in the field with a word about it if it is none", async () => {
            await on("https://example.org/");
            page.heard = false;
            await lets("what I like");
            expect([page.told.at(-1), field().value, trouble()]).toEqual([{ type: "another site", address: "what I like" }, "what I like", ["That isn’t the address of a site."]]);
            page.heard = true;
            await lets("weibo.com");
            expect([page.told.at(-1), field().value, trouble()]).toEqual([{ type: "another site", address: "weibo.com" }, "", []]);
        });

        it("is not written over by what the browser says a moment later", async () => {
            await on("chrome://newtab/");
            field().value = "wei";
            await page.stands({ waiting: "Eleven sites wait until 16:21." });
            expect(field().value).toBe("wei");
        });
    });

    it("is closed with Escape as well, and by itself when nobody stays any more", async () => {
        await open();
        await page.stands(STAYING);
        await page.press("Eleven sites wait until 16:20.");
        await page.key("Escape", document.querySelector(".sites button"));
        expect(listed()).toEqual([]);
        await page.press("Eleven sites wait until 16:20.");
        await page.stands({ stay: null, waiting: "Eleven sites will wait." });
        expect(listed()).toEqual([]);
        expect(page.buttons).toContain("Pause");
    });
});

describe("the goal", () => {
    beforeEach(async () => { await open(); });
    const field = () => document.querySelector<HTMLInputElement>("input[name=goal]");
    const enter = async () => {
        const sent = new Event("submit", { bubbles: true, cancelable: true });
        document.querySelector("form")?.dispatchEvent(sent);
        // Else the browser would load the popup anew.
        expect(sent.defaultPrevented).toBe(true);
        await page.settle();
    };
    const type = (text: string) => { const input = field(); if (input) input.value = text; };

    it("is written where it stands", async () => {
        await page.press(GOAL);
        expect([field()?.value, field()?.maxLength, document.activeElement]).toEqual([GOAL, 200, field()]);
        type("  write chapter two ");
        await enter();
        expect(page.told).toEqual([{ type: "goal", title: "write chapter two" }]);
        expect(field()).toBeNull();
    });

    it("stands there from the press on, and is the document's as soon as that has it", async () => {
        await page.press(GOAL);
        type("write chapter two");
        await enter();
        expect(page.title).toBe("write chapter two");
        // A minute of the old one was on its way.
        await page.day("two Macs", { rev: 1e6 });
        expect(page.title).toBe("write chapter two");
        await page.day("two Macs", { rev: 1e6 + 1, title: "write chapter two" });
        await page.day("two Macs", { rev: 1e6 + 2, title: "somebody else’s" });
        await page.passes(10_000);
        expect([page.title, trouble(), field()]).toEqual(["somebody else’s", [], null]);
    });

    it.each<[string, string, string, string, number]>([
        ["nobody answers", "two Macs", GOAL, "The goal is still the old one.", 5_000], ["nobody hears it", "two Macs", GOAL, "The goal is still the old one.", 0],
        ["nobody answers, and there was none", "no goal", "Set a goal", "The goal is not set.", 5_000],
        ["nobody answers, and the day has just begun", "nothing yet", QUESTION, "The goal is not set.", 5_000],
    ])("is never lost: %s", async (_, day, button, still, after) => {
        await page.day(day, { rev: 1e6 });
        await page.press(button);
        type("write chapter two");
        page.heard = after > 0;
        await enter();
        if (after > 0) {
            await page.passes(after - 10);
            expect([field(), page.title]).toEqual([null, "write chapter two"]);
        }
        await page.passes(100);
        expect([field()?.value, trouble(), page.news]).toEqual(["write chapter two", [`Cortex didn’t answer. ${still}`], `Cortex didn’t answer. ${still}`]);
        // The next press is another one, also if it says the same.
        page.heard = true;
        await enter();
        expect([page.told.length, trouble()]).toEqual([2, []]);
        await page.day("two Macs", { rev: 1e6 + 1, title: "write chapter two" });
        await page.passes(10_000);
        expect([page.title, field()]).toEqual(["write chapter two", null]);
    });

    it("is closed again if the answer has come after all, but not from under somebody who writes on", async () => {
        for (const [more, open] of [["", false], ["!", true]] as const) {
            await page.press(topOf("two Macs")[0]);
            type("write chapter two");
            await enter();
            await page.passes(5_100);
            type(`write chapter two${more}`);
            await page.day("two Macs", { rev: 1e6, title: "write chapter two" });
            await page.passes(50);
            expect([field() !== null, trouble()]).toEqual([open, []]);
            await page.day("two Macs", { rev: 1e6 + 1 });
        }
    });

    it("that nobody has taken can be left alone, and then it is no longer there", async () => {
        await page.press(GOAL);
        type("write chapter two");
        await enter();
        await page.passes(5_100);
        await page.press("Never mind");
        expect([page.title, trouble()]).toEqual([GOAL, []]);
        await page.press(GOAL);
        expect(field()?.value).toBe(GOAL);
    });

    it("that nobody has taken is there again also after something else was on the page meanwhile", async () => {
        await page.press(GOAL);
        type("write chapter two");
        await enter();
        await page.suggests("proposed", { ends: null });
        await page.passes(5_100);
        expect(field()?.value).toBe("write chapter two");
    });

    it("can be set, dropped or left alone without a key", async () => {
        await page.press(GOAL);
        expect(page.buttons).toEqual(expect.arrayContaining(["Set the goal", "No goal", "Never mind"]));
        await page.press("Never mind");
        expect([page.told, field()]).toEqual([[], null]);
        await page.press(GOAL, "No goal");
        expect(page.told).toEqual([{ type: "goal", title: "" }]);
    });

    it("is all there is to think about while it is written", async () => {
        await page.press(GOAL);
        expect(document.querySelectorAll("svg[role=img], .rows a")).toHaveLength(0);
        expect(page.buttons).not.toContain("Pause");
    });

    it("is not taken away while it is written, although a suggestion comes", async () => {
        await page.press(GOAL);
        type("write chap");
        await page.suggests("proposed", { ends: null });
        await page.day("two Macs", { rev: 1e6, detail: "One hour twenty-five on it, since 14:08." });
        expect(field()?.value).toBe("write chap");
        await page.press("Never mind");
        expect(page.title).toBe(suggestionNamed("proposed").title);
    });

    it.each<[string, () => Promise<void>, string, string]>([
        ["somebody else looks on", () => page.day("screen shared"), "Others may see this screen.", "Pause"],
        ["Cortex is paused from somewhere else", () => page.day("paused"), "Paused until 16:32.", "Resume"],
        ["Cortex goes", () => page.stands({ link: "down" }), "Cortex isn’t running on this Mac.", "Start Cortex"],
    ])("gives way at once when %s", async (_, happens, title, button) => {
        await page.press(GOAL);
        await happens();
        expect([field(), page.title, page.buttons.includes(button)]).toEqual([null, title, true]);
    });

    it("can be cleared, or left as it is", async () => {
        await page.press(GOAL);
        await enter();
        expect(page.told).toEqual([]);
        await page.press(GOAL);
        type("something else");
        await page.key("e", field());
        expect(field()?.value).toBe("something else");
        await page.key("Escape", field());
        expect([page.told, field()]).toEqual([[], null]);
        await page.press(GOAL);
        type("");
        await enter();
        expect(page.told).toEqual([{ type: "goal", title: "" }]);
    });

    it("can be one of the last ones", async () => {
        await page.day("two Macs", { recent_goals: [GOAL, "read the paper", "answer letters", "tidy up", "walk"] });
        await page.press(GOAL);
        expect(page.buttons).toEqual(expect.arrayContaining(["read the paper", "answer letters", "tidy up"]));
        expect(page.buttons).not.toContain("walk");
        await page.press("answer letters");
        expect(page.told).toEqual([{ type: "goal", title: "answer letters" }]);
    });

    it.each([["nothing yet", QUESTION], ["no goal", "Set a goal"]])("begins empty where there is none: %s", async (name, button) => {
        await page.day(name);
        await page.press(button);
        expect([field()?.value, field()?.getAttribute("aria-label")]).toEqual(["", "What are you working on?"]);
        expect(page.buttons).not.toContain("No goal");
    });

    it.each(["paused", "screen shared"])("cannot be set where another line stands in its place: %s", async (name) => {
        await page.day(name);
        expect(page.title).toBe(dayNamed(name).title);
        expect(page.buttons).not.toContain(dayNamed(name).title);
    });

    it("says what a press on it does to those who only hear its words", async () => {
        const says = () => document.querySelector(".goal")?.getAttribute("aria-description");
        expect(says()).toBe("Change the goal");
        await page.day("nothing yet", { rev: 1e6 });
        expect(says()).toBe("Set a goal");
    });
});

describe("without Cortex", () => {
    it.each([
        ["down", "Cortex isn’t running on this Mac.", ["Start Cortex"], { type: "start" }],
        ["refused", "Cortex didn’t let this browser in.", ["Open Cortex"], { type: "open" }],
        ["unlinked", "Cortex doesn’t know this browser yet.", ["Show me how"], null],
        ["outdated", "Cortex and this extension don’t fit together.", ["Get the latest"], null],
        ["starting", "Starting Cortex.", [], null],
        ["stopping", "Stopping Cortex.", [], null],
    ] as const)("%s", async (link, title, buttons, told) => {
        await open();
        await page.stands({ link });
        expect([page.title, page.buttons]).toEqual([title, buttons]);
        page.chrome.window();
        await page.press(...buttons);
        expect(page.told).toEqual(told ? [told] : []);
        // What cannot be done from here is shown on a page of its own.
        expect(page.chrome.urls().filter((url) => url.endsWith("/setup.html"))).toHaveLength(told || buttons.length === 0 ? 0 : 1);
        expect(document.querySelectorAll("footer *")).toHaveLength(buttons.length);
    });

    it("is not paused either, whatever was the last that was heard of it", async () => {
        await open("paused");
        await page.stands({ link: "down" });
        expect([page.title, page.buttons]).toEqual(["Cortex isn’t running on this Mac.", ["Start Cortex"]]);
    });

    it.each(["starting", "stopping", "down", "unlinked", "refused", "outdated"] as const)("the mark is parted, for nothing is measured: %s", async (link) => {
        await open();
        expect(page.parted).toBe(false);
        await page.stands({ link });
        expect(page.parted).toBe(true);
        await page.stands({ link: "up" });
        expect(page.parted).toBe(false);
    });

    it.each([["down", "stop", { type: "stop" }], ["down", "start", { type: "start" }], ["refused", "open", { type: "open" }]] as const)("says what did not work, and lets one try again: %s, %s", async (link, trouble, told) => {
        await open();
        await page.stands({ link, trouble });
        await page.press("Try again");
        expect(page.told).toEqual([told]);
    });
});
