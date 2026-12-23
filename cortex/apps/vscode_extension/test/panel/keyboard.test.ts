/** The panel beside a text that somebody is writing. It never takes the keyboard by itself. */
import type { Locator } from "playwright-core";
import { afterAll, beforeAll, beforeEach, describe, expect, it } from "vitest";
import views from "../../../../../contracts/views.json";
import type { Snapshot } from "../../src/snapshot";
import { type Shown, SideBar, up } from "./side-bar";

/** So long somebody needs at least to see what a press has brought. */
const A_LOOK_MS = 500;

let bar: SideBar;
beforeAll(async () => { bar = await SideBar.open(); });
afterAll(() => bar.close());

const running = (rev: number, more: object = {}): Snapshot => up({ ...views.day["two Macs"], rev, ...more });
const paused = (rev: number): Snapshot => up({ ...views.day.paused, rev });
const away = (standing: Snapshot["standing"]): Snapshot => ({ standing, day: null, suggestion: null });

let shown: Shown;
let text: Locator;
beforeEach(async () => {
    await bar.clear();
    shown = await bar.show({ beside: true });
    text = shown.page.getByRole("textbox", { name: "text" });
    await shown.draw(running(1));
});

describe("whoever writes goes on writing", () => {
    it.each<[string, readonly Snapshot[]]>([
        ["a day and a minute later the next one", [running(2), running(3)]],
        ["a suggestion, done and taken back", [
            up(views.day["two Macs"], views.suggestion.proposed), up(views.day["two Macs"], views.suggestion.done), up(views.day["two Macs"], views.suggestion.undone), running(2),
        ]],
        ["a pause that ends by itself", [paused(2), running(3)]],
        ["Cortex, which quits and starts again", [away("down"), away("starting"), away("up"), running(1)]],
        ["somebody who looks at the screen", [up({ ...views.day["screen shared"], rev: 2 }), running(3)]],
        ["the end of the day", [up({ ...views.day["day ended"], rev: 2 }), up({ ...views.day["tomorrow is set"], rev: 3 }), running(4)]],
    ])("whatever comes: %s", async (_what, pictures) => {
        // The question was opened and forgotten.
        await shown.press("Pause");
        await text.click();
        // These keys go to whoever has the keyboard, not to the text.
        const types = () => shown.page.keyboard.type("let b = 2; ");
        for (const picture of pictures) {
            await types();
            await shown.send(picture);
        }
        await types();
        expect(await text.inputValue()).toBe("let b = 2; ".repeat(pictures.length + 1));
        expect(await shown.told()).toEqual([]);
    });
});

/** Go through the panel with the Tab key, and tell what has the keyboard, and whether one sees it. */
async function walk(): Promise<{ readonly name: string; readonly ring: boolean }[]> {
    const stops = [];
    for (let step = 0; step < 20; step += 1) {
        await shown.page.keyboard.press("Tab");
        const stop = await shown.frame.evaluate(() => {
            const here = document.activeElement;
            if (!here || here === document.body) return null;
            const { outlineStyle, outlineWidth, outlineColor } = getComputedStyle(here);
            return { name: here.textContent, ring: outlineStyle === "solid" && parseFloat(outlineWidth) >= 2, colour: outlineColor };
        });
        if (!stop) break;
        // In the colour in which VS Code marks it everywhere: #3994BCB3.
        stops.push({ name: stop.name, ring: stop.ring && stop.colour.startsWith("rgba(57, 148, 188") });
    }
    return stops;
}

it("a double click is one press: it opens a question and does not answer it, and opens the app once", async () => {
    await shown.frame.getByRole("button", { name: "Pause", exact: true }).dblclick();
    expect(await shown.frame.getByRole("button", { name: "15 min", exact: true }).isVisible()).toBe(true);
    await shown.press("Keep going");
    await shown.frame.getByRole("button", { name: "Open Cortex", exact: true }).dblclick();
    expect(await shown.told()).toEqual([{ type: "app" }]);
});

describe("without a mouse", () => {
    it.each<[string, Snapshot]>([
        ["the day", running(2)], ["the end of a day", up(views.day["day ended"])], ["a suggestion", up(views.day["two Macs"], views.suggestion.proposed)],
        ["something that can be taken back", up(views.day["two Macs"], views.suggestion.done)], ["the way to start Cortex", away("down")],
    ])("%s can be reached from top to bottom, and one always sees where one is", async (_what, snapshot) => {
        await shown.draw(snapshot);
        await text.focus();
        const labels = await shown.frame.evaluate(() => [...document.querySelectorAll("button")].map(({ textContent }) => textContent));
        expect(await walk()).toEqual(labels.map((name) => ({ name, ring: true })));
    });

    it("a pause is chosen, or thought better of", async () => {
        await shown.frame.getByRole("button", { name: "Pause", exact: true }).focus();
        await shown.page.keyboard.press("Enter");
        // Here it was asked for, so the answers have the keyboard. Nobody can have read them yet.
        await shown.page.keyboard.press("Enter");
        expect(await shown.frame.evaluate(() => document.activeElement?.textContent)).toBe("15 min");
        await shown.page.keyboard.press("Escape");
        await shown.page.waitForTimeout(A_LOOK_MS);
        await shown.frame.getByRole("button", { name: "Pause", exact: true }).focus();
        await shown.page.keyboard.press("Enter");
        await shown.page.keyboard.press("Tab");
        await shown.page.waitForTimeout(A_LOOK_MS);
        await shown.page.keyboard.press("Space");
        expect(await shown.told()).toEqual([{ type: "pause", act: { kind: "pause", minutes: 60 } }]);
        // Where it can be ended again, they are already. The keyboard is not taken anywhere else after that either.
        await shown.send(paused(2));
        const here = () => shown.frame.evaluate(() => document.activeElement?.textContent);
        expect(await here()).toBe("Resume");
        await shown.page.waitForTimeout(A_LOOK_MS);
        await shown.page.keyboard.press("Enter");
        await shown.send(running(3));
        expect(await here()).toBe("Pause");
    });
});
