/**
 * The lines of a day stand where `contracts/timetable.json` says, to the hundredth of a
 * pixel. The desktop calculates the same points in Python.
 */
import { render } from "preact";
import { describe, expect, it } from "vitest";
import type { Timetable as Table } from "@shared/generated/cortex_schemas";
import { type Frame, layOut } from "@shared/ui/geometry";
import { type Size, SIZES, Timetable } from "@shared/ui/timetable";
import { Day } from "../../pages/day";
import drawings from "../../../../../contracts/timetable.json";
import views from "../../../../../contracts/views.json";

const days: Readonly<Record<string, { table: unknown }>> = views.day;
const tableOf = (day: string): Table => days[day]?.table as Table;

function drawn(day: string | Table, size: Size, width: number, hours24 = true): SVGSVGElement {
    const place = document.createElement("div"), table = typeof day === "string" ? tableOf(day) : day;
    render(<Timetable table={table} size={size} width={width} margin={size === "page" ? 56 : 24} hours24={hours24} />, place);
    return place.querySelector("svg") as SVGSVGElement;
}
/** What the pointer shows, and where it has to be for that. */
const explained = (svg: SVGSVGElement): (readonly [words: string, x: number, y: number])[] => [...svg.querySelectorAll(".near")].map((one) => {
    const at = (name: string): number => Number(one.getAttribute(name) ?? 0);
    return [one.querySelector("title")?.textContent ?? "", at("cx") + at("x") + at("width") / 2, at("cy") + at("y") + at("height") / 2];
});
/** Why something is underlined, as it is written under the lines. */
const wordsIn = (svg: SVGSVGElement): string[] => [...svg.querySelectorAll(".why")].map((each) => each.textContent ?? "");
/** The names of the Macs, and where each begins. */
const namesIn = (svg: SVGSVGElement): (readonly [name: string, x: number, y: number])[] =>
    [...svg.querySelectorAll(".name")].map((each) => [each.firstChild?.textContent ?? "", Number(each.getAttribute("x")), Number(each.getAttribute("y"))]);
const linesFrom = (svg: SVGSVGElement): string[] => svg.querySelector(".lane")?.getAttribute("d")?.match(/M[^M]+/g) ?? [];
const underlinesIn = (svg: SVGSVGElement): number => (svg.querySelector(".under")?.getAttribute("d")?.match(/M/g) ?? []).length;

describe("the timetable", () => {
    it.each(drawings.map((each) => [each.day, each.frame.name, each] as const))("%s, at the size of a %s", (day, _size, each) => {
        expect(JSON.parse(JSON.stringify(layOut(tableOf(day), each.frame as Frame)))).toEqual(each.drawing);
    });

    it("draws an even line if there is one weight for a whole stay", () => {
        const table = tableOf("two Macs"), frame = drawings[0]?.frame as Frame;
        const bodies = (...weight: number[]) => layOut({ ...table, strokes: (table.strokes ?? []).map((stroke) => ({ ...stroke, weight })) }, frame).bodies;
        expect(bodies(80)).toEqual(bodies());
        expect(bodies(80, 80)).not.toEqual(bodies());
    });

    it.each(Object.entries(SIZES))("has the measures of the contract at the size of a %s", (size, { gap, stroke, under, head }) => {
        const frame = drawings.find((each) => each.frame.name === size)?.frame;
        expect({ gap, stroke, under, top: head }).toEqual({ gap: frame?.gap, stroke: frame?.stroke, under: frame?.under, top: frame?.top });
    });

    it("says under a stretch why it is underlined, where there is room", () => {
        const page = drawn("two Macs", "page", 1440);
        expect(underlinesIn(page)).toBe(1);
        expect(wordsIn(page)).toContain("the same error");
        // A change of Macs is in the way of the first, which ends with its stretch.
        const hard = drawn("hard going", "page", 1440);
        expect(underlinesIn(hard)).toBe(2);
        const first = [...hard.querySelectorAll(".why")].find((each) => each.textContent === "four failed attempts");
        const [, end] = hard.querySelector(".under")?.getAttribute("d")?.match(/H([\d.]+)/) ?? [];
        expect(Number(first?.getAttribute("x")) + "four failed attempts".length * 7).toBeCloseTo(Number(end));
        expect(wordsIn(hard)).toContain("the same error");
        // In less room there is none for the second between the first and now.
        const narrow = drawn("hard going", "page", 830);
        expect(underlinesIn(narrow)).toBe(2);
        expect(wordsIn(narrow)).not.toContain("the same error");
    });

    it("has only the line where there is no room for words", () => {
        const window = drawn("two Macs", "window", 400);
        expect(underlinesIn(window)).toBe(1);
        expect(wordsIn(window)).toEqual([]);
        expect(underlinesIn(drawn("two Macs", "small", 112))).toBe(0);
    });

    it.each([["page", 1440, 56], ["window", 400, 24]] as const)("has the name of each of several Macs before its line, at the size of a %s", (size, width, margin) => {
        for (const day of Object.keys(days)) {
            const { lanes = [] } = tableOf(day), svg = drawn(day, size, width), { gap, head, names } = SIZES[size];
            // The longest of them says where the lines begin, and the hours with them.
            const begin = margin + 7 * Math.max(...lanes.map(({ label }) => label.length)) + 12;
            const heights = lanes.map((_, index) => head + index * gap);
            if (lanes.length < 2) {
                expect([day, namesIn(svg), linesFrom(svg)]).toEqual([day, [], [`M0 ${head}H${width}`]]);
                continue;
            }
            expect([day, namesIn(svg)]).toEqual([day, lanes.map(({ label }, index) => [label, margin, (heights[index] ?? 0) + names])]);
            expect(linesFrom(svg)).toEqual(heights.map((y) => `M${begin} ${y}H${width}`));
            expect(Number(svg.querySelector("text:not(.name)")?.getAttribute("x"))).toBe(begin);
        }
        expect(namesIn(drawn("two Macs", "popup", 360)).concat(namesIn(drawn("two Macs", "small", 112)))).toEqual([]);
    });

    it("is as light on a narrow page as in the window of the app", () => {
        const sizeAt = (width: number): string | null | undefined => {
            const place = document.createElement("div");
            render(<Day table={tableOf("two Macs")} width={width} />, place);
            return place.querySelector("svg")?.getAttribute("class");
        };
        expect([420, 700, 701, 1_440].map(sizeAt)).toEqual(["day window", "day window", "day page", "day page"]);
    });

    it("leaves a name where it is, whatever the day is like", () => {
        const table = tableOf("two Macs"), half = 1_800_000, places = namesIn(drawn(table, "page", 1280));
        for (let now = table.start; now <= table.end; now += half) expect(namesIn(drawn({ ...table, now }, "page", 1280))).toEqual(places);
        expect(namesIn(drawn({ ...table, strokes: [], now: null }, "page", 1280))).toEqual(places);
    });

    it("cuts a name that would take the room of the hours, and tells the pointer all of it", () => {
        const table = tableOf("two Macs"), long = "The MacBook Pro I carry around with me everywhere";
        const lanes = [{ label: long, here: true }, { label: "Mac Studio", here: false }];
        for (const [size, width, most] of [["window", 400, 96], ["page", 1440, 160]] as const) {
            const svg = drawn({ ...table, lanes }, size, width), [cut, whole] = svg.querySelectorAll(".name");
            const said = cut?.firstChild?.textContent ?? "";
            expect(said.endsWith("…") && long.startsWith(said.slice(0, -1).trimEnd())).toBe(true);
            expect(said.length * 7).toBeLessThanOrEqual(most);
            expect([cut?.querySelector("title")?.textContent, whole?.textContent]).toEqual([long, "Mac Studio"]);
            expect(linesFrom(svg)[0]).toMatch(`M${(size === "page" ? 56 : 24) + most + 12} `);
        }
    });

    it("has a ring of the moment of a pause beside the bars, and not on them", () => {
        const table = tableOf("two Macs"), at = table.now ?? 0, spoken: Table = { ...table, marks: [{ lane: 0, at }] };
        const ringOf = (svg: SVGSVGElement): number => Number(svg.querySelector(".spoke")?.getAttribute("cx"));
        for (const [size, width] of [["page", 1440], ["window", 400], ["popup", 360]] as const) {
            const place = document.createElement("div");
            const x = ringOf(drawn(spoken, size, width));
            render(<Timetable table={spoken} size={size} width={width} margin={size === "page" ? 56 : 24} held />, place);
            const held = place.querySelector("svg") as SVGSVGElement, { band, ring } = SIZES[size];
            const [, first] = /^M([\d.]+)/.exec(held.querySelector(".held")?.getAttribute("d") ?? "") ?? [];
            expect(ringOf(held) + ring).toBeLessThan(Number(first));
            expect(x - ringOf(held)).toBeLessThan(band + ring);
        }
    });

    it("explains to the pointer what each ring and each underline stands for, at every size that has them", () => {
        for (const [size, width] of [["page", 1440], ["window", 400], ["popup", 360]] as const) {
            const svg = drawn("hard going", size, width), { gap } = SIZES[size];
            const told = explained(svg), rings = [...svg.querySelectorAll(".spoke")].map((ring) => [Number(ring.getAttribute("cx")), Number(ring.getAttribute("cy"))]);
            expect(told.map(([words]) => words)).toEqual([
                "10:30 to 10:53, four failed attempts.", "14:21 to 14:58, the same error.", "Cortex spoke at 10:36.", "Cortex spoke at 14:29.",
            ]);
            expect(told.slice(2).map(([, x, y]) => [x, y])).toEqual(rings);
            // The first underline, in the middle of itself and as far below its Mac as it is drawn.
            const [, from, y, to] = /^M([\d.]+) ([\d.]+)H([\d.]+)/.exec(svg.querySelector(".under")?.getAttribute("d") ?? "")?.map(Number) ?? [];
            expect(told[0]?.[1]).toBeCloseTo((Number(from) + Number(to)) / 2, 0);
            expect(Math.abs(Number(told[0]?.[2]) - Number(y))).toBeLessThan(gap / 2);
        }
        expect(explained(drawn("hard going", "small", 112))).toEqual([]);
        expect(explained(drawn("two Macs", "popup", 360, false)).at(-1)?.[0]).toBe("Cortex spoke at 11:58 am.");
    });

    it("tells the pointer of the right stretch, although one of them is on no line", () => {
        const table = tableOf("hard going"), [first, second] = table.underlined ?? [];
        if (!first || !second) throw new Error("nothing is underlined");
        const lost = { ...first, lane: 7, text: "nobody knows where" };
        expect(explained(drawn({ ...table, underlined: [lost, second], marks: [] }, "page", 1440)).map(([words]) => words)).toEqual([expect.stringContaining(second.text)]);
    });

    it("writes only as many hours as have room, and draws the lines of all of them", () => {
        const table = tableOf("two Macs"), { ticks = [] } = table;
        const [half, whole] = [ticks.map((tick) => ({ ...tick, label: `${tick.label} o’clock` })), ticks.map(({ label }) => label)];
        const hours = (svg: SVGSVGElement): (string | null)[] => [...svg.querySelectorAll("text:not(.name, .why)")].map(({ textContent }) => textContent);
        const lines = (svg: SVGSVGElement): number => (svg.querySelector(".hour")?.getAttribute("d")?.match(/M/g) ?? []).length;
        for (const [width, labels, expected] of [[360, ticks, whole], [170, ticks, whole], [360, half, ["8 o’clock", "12 o’clock", "16 o’clock"]], [170, half, ["8 o’clock", "16 o’clock"]]] as const) {
            const svg = drawn({ ...table, ticks: [...labels] }, "popup", width);
            expect([width, hours(svg), lines(svg)]).toEqual([width, expected, ticks.length]);
        }
    });

    it("tells no more than when somebody worked while others see the screen", () => {
        const shared = drawn("screen shared", "page", 1440);
        expect(underlinesIn(shared)).toBe(0);
        // Two points above and two below for every stay, all as far from the line.
        const page = drawings.find((each) => each.day === "screen shared" && each.frame.name === "page")?.drawing;
        expect(page?.bodies.map((body) => body.length)).toEqual(page?.lines.map((line) => 2 * line.length));
    });
});
