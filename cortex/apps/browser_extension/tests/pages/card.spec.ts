/** How it stands with a suggestion on a page, at any time of the day. The desktop's half of these is in `test_suggestion_model.py`. */
import { describe, expect, it } from "vitest";
import { type Card, mayPress, NO_ANSWER, news, Standing } from "@shared/ui/card";
import type { SuggestionView } from "../../between/snapshot";
import { suggestionNamed } from "../support/documents";

const NOW = 1_797_949_680_000, MINUTE = 60_000;

/** A state of the contract, as a later document perhaps. */
const view = (name: string, change: Partial<SuggestionView> = {}): SuggestionView => ({ ...suggestionNamed(name), ...change });
function knowing(name: string, change: Partial<SuggestionView> = {}): Standing {
    const standing = new Standing();
    standing.hear(view(name, change), NOW);
    return standing;
}
const isThere = (standing: Standing, now = NOW, held = false): boolean => standing.card(now, held) !== null;
function seen(standing: Standing, now = NOW, held = false): Card {
    const card = standing.card(now, held);
    if (!card) throw new Error("there is nothing to see");
    return card;
}

describe("when it is to be seen", () => {
    it("goes when its time is over", () => {
        const standing = knowing("undone", { ends: NOW + 10_000 });
        expect([isThere(standing, NOW + 9_999), isThere(standing, NOW + 10_000)]).toEqual([true, false]);
    });

    it("does not go from under somebody, but nor does it stay for ever", () => {
        const standing = knowing("undone", { ends: NOW + 10_000 }), ends = NOW + 10_000;
        expect([0, MINUTE - 1, MINUTE].map((after) => isThere(standing, ends + after, true))).toEqual([true, true, false]);
    });

    it("goes when Cortex has nothing more to say about it, but not from under somebody", () => {
        const standing = knowing("undone", { ends: null });
        standing.hear(null, NOW);
        expect([isThere(standing), isThere(standing, NOW, true)]).toEqual([false, true]);
        // To say so once more does not make it stay longer.
        standing.hear(null, NOW + MINUTE);
        expect(isThere(standing, NOW + MINUTE, true)).toBe(false);
    });

    it.each([["done", "Too late to undo."], ["proposed", "It is over."]])("then says so in the place of the button: %s", (name, note) => {
        const standing = knowing(name, { ends: NOW });
        expect(seen(standing, NOW, true)).toMatchObject({ main: null, note, over: true });
    });

    it("stays while somebody waits for what they pressed, whatever the clock says", () => {
        const standing = knowing("proposed", { ends: NOW + 10_000 });
        standing.press("do");
        expect(seen(standing, NOW + 11_000)).toMatchObject({ waits: true, over: false, main: { act: "do" } });
        standing.nobodyAnswers();
        expect(isThere(standing, NOW + 11_000)).toBe(false);
    });

    it("stays without an end, and is looked at again only when that may be another answer", () => {
        expect(knowing("uncertain").lookAgain(NOW)).toBeNull();
        const standing = knowing("undone", { ends: NOW + 10_000 });
        // Afterwards to see whether they have gone. And a timer stands still while the Mac sleeps.
        expect([standing.lookAgain(NOW), standing.lookAgain(NOW + 10_000), knowing("done", { ends: NOW + 26 * 86_400_000 }).lookAgain(NOW)]).toEqual([10_000, 500, MINUTE]);
    });

    it("is another one as soon as another one is there", () => {
        const standing = knowing("proposed");
        standing.press("not_now");
        standing.hear(view("proposed", { rev: 2, id: "int_another" }), NOW);
        expect(seen(standing).view.id).toBe("int_another");
        standing.hear(null, NOW);
        standing.hear(view("proposed", { rev: 3, id: "int_third" }), NOW);
        expect(isThere(standing)).toBe(true);
    });

    it("begins with nothing", () => {
        const standing = new Standing();
        standing.hear(null, NOW);
        expect([isThere(standing, NOW, true), standing.lookAgain(NOW)]).toEqual([false, null]);
    });
});

describe("what the person does", () => {
    it("is agreed to once, until there is an answer", () => {
        const standing = knowing("proposed");
        expect([standing.press("do"), seen(standing).waits]).toEqual([true, true]);
        // A page may say the same document many times.
        standing.hear(view("proposed"), NOW);
        expect(seen(standing).waits).toBe(true);
        standing.hear(view("proposed", { rev: 2 }), NOW);
        expect(seen(standing).waits).toBe(false);
    });

    it("can be done again if nobody has answered", () => {
        const standing = knowing("done");
        standing.nobodyAnswers();
        expect(seen(standing).trouble).toBe("");
        standing.press("undo");
        standing.nobodyAnswers();
        expect(seen(standing)).toMatchObject({ waits: false, trouble: NO_ANSWER, main: { act: "undo" } });
        standing.press("undo");
        // It may still come.
        expect(seen(standing)).toMatchObject({ waits: true, trouble: "" });
    });

    it.each([["proposed", "not_now"], ["done", "close"], ["a break", "breathe"]] as const)("a way out waits for nobody: %s, %s", (name, act) => {
        const standing = knowing(name);
        expect([standing.press(act), isThere(standing)]).toEqual([true, false]);
    });

    it("to ask Claude agrees to nothing: there is one answer to wait for, and it can still be turned down", () => {
        const standing = knowing("Claude can be asked"), may = () => (["ask", "do", "not_now"] as const).map((act) => mayPress(act, seen(standing, NOW, true)));
        expect([may(), standing.press("ask"), may()]).toEqual([[true, true, true], true, [false, false, true]]);
        expect([standing.press("not_now"), isThere(standing)]).toEqual([true, false]);
        // What came of the question brings nothing back.
        standing.hear(view("Claude can be asked", { rev: 2 }), NOW);
        expect(isThere(standing)).toBe(false);
        standing.hear(view("Claude can be asked", { rev: 3, id: "int_another", ends: NOW }), NOW);
        expect(may()).toEqual([false, false, true]);
    });

    it.each(["awaited", "missing"])("whoever turns away from what they agreed to has not turned it down, and sees what has come of it: %s", (answer) => {
        const standing = knowing("proposed");
        standing.press("do");
        if (answer === "missing") standing.nobodyAnswers();
        expect([standing.press("not_now"), isThere(standing)]).toEqual([false, false]);
        // That it is being done is nothing new to them.
        standing.hear(view("working", { rev: 2 }), NOW);
        expect(isThere(standing)).toBe(false);
        standing.hear(view("done", { rev: 3 }), NOW);
        expect([isThere(standing), standing.press("close"), isThere(standing)]).toEqual([true, true, false]);
    });

    it("what they were waiting for when Cortex had nothing more to say is over", () => {
        const standing = knowing("proposed");
        standing.press("do");
        standing.hear(null, NOW);
        expect(isThere(standing, NOW, true)).toBe(false);
        // Something has come of it after all.
        standing.hear(view("done", { rev: 2 }), NOW);
        expect(isThere(standing)).toBe(true);
    });
});

describe("what is read to those who listen", () => {
    const card = (name: string, change: Partial<SuggestionView> = {}): Card => seen(knowing(name, { ends: null, ...change }));

    it("is all of it when it comes, and whose idea it is", () => {
        const { title, text } = suggestionNamed("proposed"), done = suggestionNamed("done"), blocked = suggestionNamed("cannot act");
        expect(news(null, card("proposed"))).toBe(`Cortex suggests: ${title} ${text}`);
        expect(news(null, card("done"))).toBe(`${done.title} ${done.text}`);
        // Where there is nothing to press, it says why.
        expect(news(null, card("cannot act"))).toContain(blocked.note);
    });

    it("is not that the minutes run", () => {
        expect(news(card("done"), card("done", { rev: 2, note: "for three more minutes" }))).toBe("");
        expect(news(card("done"), card("done"))).toBe("");
    });

    it("is what has come of a press, or that nothing has", () => {
        const { title, text } = suggestionNamed("undone");
        expect(news(card("done"), card("undone", { rev: 2 }))).toBe([title, text].filter(Boolean).join(" "));
        const standing = knowing("done", { ends: null }), before = seen(standing);
        standing.press("undo");
        const waiting = seen(standing);
        expect(news(before, waiting)).toBe("");
        standing.nobodyAnswers();
        expect(news(waiting, seen(standing))).toBe(NO_ANSWER);
    });

    it("is that it is too late, where the button was", () => {
        const standing = knowing("done", { ends: NOW + 1_000 });
        expect(news(seen(standing), seen(standing, NOW + 1_000, true))).toBe("Too late to undo.");
    });
});
