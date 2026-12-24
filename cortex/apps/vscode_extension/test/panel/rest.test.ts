/**
 * What the panel does while nothing happens. Counted, not timed: on a busy
 * machine times vary by a factor of four, while counts stay what they are.
 */
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import views from "../../../../../contracts/views.json";
import { named, type Shown, SideBar, STATES, up } from "./side-bar";

const WATCHED_MS = 3_000;

let bar: SideBar;
beforeAll(async () => { bar = await SideBar.open(); });
afterEach(() => bar.clear());
afterAll(() => bar.close());

/** Everything Chromium does for this page in three seconds. */
async function watch({ page }: Shown): Promise<Record<string, number>> {
    // It may still be busy with the beginning.
    await page.waitForTimeout(1_000);
    const devtools = await page.context().newCDPSession(page);
    const counts: Record<string, number> = { FireAnimationFrame: 0, Paint: 0, Layout: 0, TimerFire: 0, FunctionCall: 0 };
    devtools.on("Tracing.dataCollected", ({ value }) => {
        for (const { name, ph } of value as unknown as { name: string; ph: string }[]) if (name in counts && "XIi".includes(ph)) counts[name] = (counts[name] ?? 0) + 1;
    });
    const over = new Promise((resolve) => { devtools.once("Tracing.tracingComplete", resolve); });
    await devtools.send("Tracing.start", { transferMode: "ReportEvents", traceConfig: { includedCategories: ["devtools.timeline", "disabled-by-default-devtools.timeline"] } });
    await page.waitForTimeout(WATCHED_MS);
    await devtools.send("Tracing.end");
    await over;
    return counts;
}

const moving = ({ frame }: Shown): Promise<number> => frame.evaluate(() => document.getAnimations().length);

describe("at rest", () => {
    it.each([
        ["two Macs", 700], ["two Macs", 200], ["paused", 700], ["suggestion, proposed", 700], ["suggestion, done", 700], ["Cortex is down", 700],
    ])("nothing is drawn or counted down: '%s', %i px high", async (name, height) => {
        const shown = await bar.show({ height });
        await shown.draw(named(name).snapshot);
        expect(await watch(shown)).toEqual({ FireAnimationFrame: 0, Paint: 0, Layout: 0, TimerFire: 0, FunctionCall: 0 });
    });

    it("nothing moves in any state, not even while something is being done", async () => {
        const shown = await bar.show(), found: string[] = [];
        for (const { name, snapshot, presses } of STATES) {
            await shown.draw(snapshot, presses);
            if (await moving(shown) > 0) found.push(name);
        }
        expect(found).toEqual([]);
    });
});

describe("something that is done now", () => {
    /** How many of its rings are being filled. */
    async function fills(shown: Shown): Promise<number> {
        const { day, done, working } = { day: views.day["two Macs"], ...views.suggestion };
        await shown.draw(up(day, working));
        await shown.send(up(day, { ...done, rev: working.rev + 1 }));
        return moving(shown);
    }

    it("fills its ring", async () => expect(await fills(await bar.show())).toBeGreaterThan(0));

    it.each([["VS Code", { still: true }, false], ["the Mac", {}, true]] as const)("does so at once if %s is told to let nothing move", async (_who, look, reduced) => {
        const shown = await bar.show(look);
        if (reduced) await shown.page.emulateMedia({ reducedMotion: "reduce" });
        expect(await fills(shown)).toBe(0);
    });
});

it("the day is drawn for the room there is, also after the side bar was made wider or narrower", async () => {
    const shown = await bar.show({ width: 300 });
    await shown.draw(named("two Macs").snapshot);
    const drawn = () => shown.frame.evaluate(() => {
        const lane = document.querySelector<SVGPathElement>(".lane")?.getBBox();
        return [document.querySelector("svg.day")?.getBoundingClientRect().width, lane && lane.x + lane.width];
    });
    for (const width of [300, 420, 280]) {
        await shown.page.setViewportSize({ width, height: 700 });
        await expect.poll(drawn).toEqual([width, width]);
    }
});

it("the words are in Cortex's own type, and not in a stand-in from the system", async () => {
    const shown = await bar.show();
    await shown.draw(named("two Macs").snapshot);
    const loaded = await shown.frame.evaluate(() => [...document.fonts].filter(({ status }) => status === "loaded").map(({ family }) => family.replace(/"/g, "")));
    expect(loaded).toContain("Ysabeau Office");
});
