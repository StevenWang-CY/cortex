/**
 * In a real browser, with the real letters, a day stands where `contracts/timetable.json` says. How
 * wide the names of the Macs are decides where the lines begin, and the desktop measures them itself.
 */
import { afterAll, afterEach, beforeAll, expect, it } from "vitest";
import { type Drawing, shapeOf } from "@shared/ui/geometry";
import drawings from "../../../../../contracts/timetable.json";
import { dayNamed } from "../support/documents";
import { Gallery } from "../support/gallery";

let gallery: Gallery;
beforeAll(async () => { gallery = await Gallery.open(); });
afterEach(() => gallery.clear());
afterAll(() => gallery.close());

const DRAWN = drawings.filter(({ frame }) => frame.name === "page" || frame.name === "window");

it.each(DRAWN.map((each) => [each.day, each.frame.name, each] as const))("%s, at the size of a %s", async (day, _, { frame, drawing }) => {
    const page = await gallery.show({ page: "newtab", day, width: frame.width });
    const { lines, stays, names } = await page.locator("main > svg.day").evaluate((svg) => ({
        lines: svg.querySelector(".lane")?.getAttribute("d"), stays: svg.querySelector(".stay")?.getAttribute("d"),
        names: [...svg.querySelectorAll<SVGTextElement>(".name")].map((name) => [name.textContent, Math.ceil(name.getComputedTextLength())] as const),
    }));
    expect(lines).toBe(drawing.lanes.map((y) => `M${drawing.begin} ${y}H${frame.width}`).join(""));
    expect(stays).toBe(shapeOf(drawing.bodies as unknown as Drawing["bodies"]));
    // They are whole, and the column is as wide as the longest of them.
    const { lanes = [] } = dayNamed(day).table;
    expect(names.map(([name]) => name)).toEqual(lanes.length > 1 ? lanes.map(({ label }) => label) : []);
    expect(Math.max(0, ...names.map(([, long]) => long))).toBe(drawing.room);
});
