/**
 * Presses that are on their way while the panel becomes another one, with a real mouse and
 * real keys. A press counts once, and only for something that can have been seen there.
 */
import { afterAll, beforeAll, beforeEach, describe, expect, it } from "vitest";
import views from "../../../../../contracts/views.json";
import type { Press } from "../../src/panel/between";
import type { Snapshot } from "../../src/snapshot";
import { type Shown, SideBar, up } from "./side-bar";

let bar: SideBar;
beforeAll(async () => { bar = await SideBar.open(); });
beforeEach(() => bar.clear());
afterAll(() => bar.close());

const DAY = views.day["two Macs"], { proposed: PROPOSED, undone: UNDONE, done: DONE } = views.suggestion, TWO = views.suggestion["two steps"];
const [ROW, , LAST] = DAY.pick_up.map(({ title, detail }) => `${title} ${detail}`);

/** What was pressed, in a few words. */
const told = async (shown: Shown): Promise<string[]> => (await shown.told()).map((press: Press) => (
    press.type === "suggestion" ? `${press.act.act} ${press.act.id}` : press.type === "pick up" ? `opens ${press.act.ids.join(", ")}` : press.type
));

/** Take the pointer to the middle of a button, and leave it there. */
async function pointAt(shown: Shown, name: string): Promise<void> {
    const box = await shown.button(name).boundingBox();
    if (!box) throw new Error(`there is no button '${name}'`);
    await shown.page.mouse.move(box.x + Math.min(40, box.width / 2), box.y + box.height / 2);
}

async function press(shown: Shown, after = 0): Promise<void> {
    await shown.page.waitForTimeout(after);
    await shown.page.mouse.down();
    await shown.page.mouse.up();
}

describe.each([220, 300, 360])("at %i px", (width) => {
    it.each<[string, Snapshot, string, Snapshot]>([
        ["a suggestion in the place of a row", up(DAY), String(ROW), up(DAY, TWO)],
        ["a suggestion in the place of the last row", up(DAY), String(LAST), up(DAY, PROPOSED)],
        ["another suggestion in the place of the last one", up(DAY, UNDONE), "Got it", up(DAY, { ...PROPOSED, rev: UNDONE.rev + 1 })],
        ["the day in the place of a suggestion that somebody has turned down", up(DAY, PROPOSED), "Not now", up(DAY, PROPOSED)],
    ])("a press that is on its way goes nowhere if something else comes: %s", async (_what, before, name, after) => {
        const shown = await bar.show({ width, height: 900 });
        await shown.draw(before);
        await shown.look();
        await pointAt(shown, name);
        const turnedDown = name === "Not now";
        if (turnedDown) await press(shown);
        await shown.send(after);
        await press(shown, 200);
        expect(await told(shown)).toEqual(turnedDown ? [`not_now ${PROPOSED.id}`] : []);
    });
});

it("a last word does not go from under somebody who is on it, and goes as soon as they are not", async () => {
    const shown = await bar.show();
    await shown.draw(up(DAY, UNDONE));
    await shown.look();
    await pointAt(shown, "Got it");
    await shown.send(up(DAY));
    await shown.page.waitForTimeout(700);
    expect(await shown.button("Got it").isVisible()).toBe(true);
    await shown.page.mouse.move(1, 1);
    await shown.button("Pause").waitFor();
    await expect.poll(() => shown.button("Got it").count()).toBe(0);
    expect(await told(shown)).toEqual([]);
});

it.each([220, 300, 360])("an Undo whose time is over cannot be pressed, says so, and moves nothing, at %i px", async (width) => {
    const shown = await bar.show({ width });
    await shown.draw(up(DAY, DONE));
    await shown.look();
    const undo = DONE.main.label;
    await pointAt(shown, undo);
    const before = await shown.button("Got it").boundingBox();
    await shown.send(up(DAY));
    await expect.poll(() => shown.frame.locator(".late .note").textContent()).toBe("Too late to undo.");
    await press(shown);
    expect([await shown.button(undo).count(), await told(shown), await shown.button("Got it").boundingBox()]).toEqual([0, [], before]);
});

it("a double click is one press: it opens a question and does not answer it, and opens the app once", async () => {
    const shown = await bar.show();
    await shown.draw(up(DAY));
    await shown.look();
    await shown.button("Pause").dblclick();
    expect(await shown.button("15 min").isVisible()).toBe(true);
    await shown.press("Never mind");
    await shown.look();
    await shown.button("Open Cortex").dblclick();
    expect(await told(shown)).toEqual(["app"]);
});

it("Return hit twice sets the goal, and does not open its field again", async () => {
    const shown = await bar.show();
    await shown.draw(up(DAY), [DAY.title]);
    await shown.page.keyboard.type("write chapter two");
    await shown.page.keyboard.press("Enter");
    await shown.page.keyboard.press("Enter");
    expect([await told(shown), await shown.frame.getByRole("textbox").count()]).toEqual([["goal"], 0]);
});

it("a goal that nobody has taken is there again, with everything that was written", async () => {
    const shown = await bar.show(), words = "write chapter two";
    await shown.draw(up(DAY), [DAY.title]);
    await shown.page.keyboard.type(words);
    await shown.page.keyboard.press("Enter");
    expect(await shown.frame.getByRole("heading", { level: 1 }).textContent()).toBe(words);
    const field = shown.frame.getByRole("textbox");
    await field.waitFor();
    expect(await field.inputValue()).toBe(words);
    await shown.frame.getByText("Cortex didn’t answer. The goal is still the old one.").first().waitFor();
    // They are here, and can go on writing.
    await shown.page.keyboard.type("!");
    expect(await field.inputValue()).toBe(`${words}!`);
});
