import { expect, test } from "vitest";
import { named } from "../support/program";

test("on a Mac no test starts a browser that belongs to somebody", () => {
    expect(() => named("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge", "darwin")).toThrow("Playwright's Chromium only");
    expect(named("", "darwin")).toBeUndefined();
});

test("elsewhere the tests take the browser they are told to take", () => {
    expect(named("/usr/bin/microsoft-edge", "linux")).toBe("/usr/bin/microsoft-edge");
    expect(named("", "linux")).toBeUndefined();
});
