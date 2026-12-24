/** When a press counts. Where things move, a real browser has to say so: `tests/browser/pressing.spec.ts`. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { JUST_NOW_MS, pressOnce } from "@shared/ui/once";
import { LOST_MS } from "@shared/ui/pressed";
import { listenHere, say } from "@shared/ui/said";

let page: Document;
let pressed: string[];
beforeEach(() => {
    vi.useFakeTimers({ now: 1_797_949_680_000 });
    vi.spyOn(Event.prototype, "timeStamp", "get").mockImplementation(() => performance.now());
    page = document.implementation.createHTMLDocument("a page");
    pressed = [];
    page.addEventListener("click", ({ target }) => { pressed.push((target as HTMLElement).textContent); });
});
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); });

function put(words: string, tag = "button"): HTMLElement {
    const one = page.createElement(tag);
    one.textContent = words;
    page.body.append(one);
    return one;
}
/** Whatever watches the page is told in between. */
const passes = (milliseconds: number) => vi.advanceTimersByTimeAsync(milliseconds);
const click = (one: Element, detail = 1): boolean => one.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail }));
const strike = (one: Element, key: string, repeat = false): boolean => one.dispatchEvent(new KeyboardEvent("keydown", { key, repeat, bubbles: true, cancelable: true }));

it("has the same patience as the desktop", () => {
    // `JUST_NOW` in `ui/ask.py`, and the waiting of `views/waiting.py`.
    expect([JUST_NOW_MS, LOST_MS]).toEqual([400, 5_000]);
});

describe("with the mouse", () => {
    it("a press counts once, and once more after a while", async () => {
        const one = put("Pause");
        pressOnce(page);
        await passes(JUST_NOW_MS);
        click(one);
        await passes(JUST_NOW_MS - 1);
        click(one, 2);
        await passes(JUST_NOW_MS);
        click(one, 3);
        expect(pressed).toEqual(["Pause", "Pause"]);
    });

    it("nothing can be pressed that has only just come, or says something else since", async () => {
        const one = put("Got it");
        pressOnce(page);
        await passes(JUST_NOW_MS);
        const other = put("Open it");
        one.textContent = "Do both";
        await passes(JUST_NOW_MS - 1);
        click(one);
        click(other);
        expect(pressed).toEqual([]);
        await passes(JUST_NOW_MS);
        click(one);
        click(other);
        expect(pressed).toEqual(["Do both", "Open it"]);
    });

    it("the same is true of a link, whichever button of the mouse it is", async () => {
        pressOnce(page);
        const link = put("The paper", "a");
        await passes(100);
        expect([click(link), link.dispatchEvent(new MouseEvent("auxclick", { bubbles: true, cancelable: true, button: 1, detail: 1 }))]).toEqual([false, false]);
        await passes(JUST_NOW_MS);
        expect(link.dispatchEvent(new MouseEvent("auxclick", { bubbles: true, cancelable: true, button: 1, detail: 1 }))).toBe(true);
    });

    it("whoever goes on to something else that has been there may be as quick as they like", async () => {
        const [one, other] = [put("Pause"), put("Stay on this")];
        pressOnce(page);
        await passes(JUST_NOW_MS);
        click(one);
        await passes(50);
        click(other);
        expect(pressed).toEqual(["Pause", "Stay on this"]);
    });

    it("what is no button is nobody's business", () => {
        pressOnce(page);
        const words = put("A sentence", "p");
        expect([click(words), click(words, 2)]).toEqual([true, true]);
    });
});

describe("with a key", () => {
    it("Return that is held down goes on in a field, and presses nothing that has come instead of it", async () => {
        const [field, one] = [put("", "input"), put("finish the test")];
        pressOnce(page);
        await passes(JUST_NOW_MS);
        expect([strike(field, "Enter"), strike(field, "Enter", true)]).toEqual([true, true]);
        await passes(2 * JUST_NOW_MS);
        expect(strike(one, "Enter", true)).toBe(false);
        expect(strike(one, "Enter")).toBe(true);
    });

    it("Return hit twice in a field does not press the button that has come instead of it", async () => {
        const [field, one] = [put("", "input"), put("finish the test")];
        pressOnce(page);
        await passes(JUST_NOW_MS);
        strike(field, "Enter");
        await passes(JUST_NOW_MS - 1);
        expect(strike(one, "Enter")).toBe(false);
        await passes(JUST_NOW_MS);
        expect(strike(one, "Enter")).toBe(true);
    });

    it("Return in a field presses the button of its form, however new that is", async () => {
        pressOnce(page);
        const [field, one] = [put("", "input"), put("Set the goal")];
        await passes(20);
        field.focus();
        Object.defineProperty(page, "activeElement", { configurable: true, value: field });
        expect(click(one, 0)).toBe(true);
        Object.defineProperty(page, "activeElement", { configurable: true, value: one });
        expect(click(one, 0)).toBe(false);
    });
});

describe("those who listen", () => {
    it("hear what is new, also if it says the same as before, and nothing else", () => {
        listenHere(page);
        const region = page.querySelector("[role=status]");
        const heard: (string | null)[] = [];
        for (const words of ["Paused until 16:32.", "", "Paused until 16:32.", "Paused until 16:32.", "Cortex didn’t answer."]) {
            const before = region?.textContent;
            say(words);
            heard.push(region?.textContent === before ? null : region?.textContent.trim() ?? "");
        }
        expect(heard).toEqual(["Paused until 16:32.", null, "Paused until 16:32.", "Paused until 16:32.", "Cortex didn’t answer."]);
    });

    it("come upon nothing later that was so once", async () => {
        listenHere(page);
        const there = () => page.querySelector("[role=status]")?.textContent;
        say("Paused until 16:32.");
        await passes(6_000);
        say("Cortex didn’t answer.");
        await passes(6_000);
        // A voice that has something else to say comes to it late.
        expect(there()).toBe("Cortex didn’t answer.");
        await passes(6_000);
        expect(there()).toBe("");
    });
});
