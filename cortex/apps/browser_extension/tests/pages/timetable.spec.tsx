/**
 * The lines of a day stand where `contracts/timetable.json` says, to the hundredth of a
 * pixel. The desktop calculates the same points in Python.
 */
import { render } from "preact";
import { describe, expect, it } from "vitest";
import type { Timetable as Table } from "@shared/generated/cortex_schemas";
import { type Frame, layOut } from "@shared/ui/geometry";
import { type Size, SIZES, Timetable } from "@shared/ui/timetable";
import drawings from "../../../../../contracts/timetable.json";
import views from "../../../../../contracts/views.json";

const days: Readonly<Record<string, { table: unknown }>> = views.day;
const tableOf = (day: string): Table => days[day]?.table as Table;

function drawn(day: string, size: Size, width: number): SVGSVGElement {
    const place = document.createElement("div");
    render(<Timetable table={tableOf(day)} size={size} width={width} margin={size === "page" ? 56 : 24} />, place);
    return place.querySelector("svg") as SVGSVGElement;
}
const wordsIn = (svg: SVGSVGElement): string[] => [...svg.querySelectorAll(".name")].map((each) => each.textContent ?? "");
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
        expect(wordsIn(page)).toContain("the same error for 27 minutes");
        // A change of Macs is in the way of the first, which ends with its stretch. Between that and
        // now there is no room for the second.
        const hard = drawn("hard going", "page", 1440);
        expect(underlinesIn(hard)).toBe(2);
        const first = [...hard.querySelectorAll(".name")].find((each) => each.textContent === "four failed attempts");
        const [, end] = hard.querySelector(".under")?.getAttribute("d")?.match(/H([\d.]+)/) ?? [];
        expect(Number(first?.getAttribute("x")) + "four failed attempts".length * 7).toBeCloseTo(Number(end));
        expect(wordsIn(hard)).not.toContain("the same error for 37 minutes");
    });

    it("has only the line where there is no room for words", () => {
        const window = drawn("two Macs", "window", 400);
        expect(underlinesIn(window)).toBe(1);
        expect(wordsIn(window)).toEqual(["MacBook Pro", "Mac Studio"]);
        expect(underlinesIn(drawn("two Macs", "small", 112))).toBe(0);
    });

    it("tells no more than when somebody worked while others see the screen", () => {
        const shared = drawn("screen shared", "page", 1440);
        expect(underlinesIn(shared)).toBe(0);
        // Two points above and two below for every stay, all as far from the line.
        const page = drawings.find((each) => each.day === "screen shared" && each.frame.name === "page")?.drawing;
        expect(page?.bodies.map((body) => body.length)).toEqual(page?.lines.map((line) => 2 * line.length));
    });
});
