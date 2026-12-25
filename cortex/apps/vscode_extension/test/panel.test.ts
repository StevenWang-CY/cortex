/** The extension's side of the panel. The page itself is in `page.test.tsx`. */
import { beforeEach, describe, expect, it } from "vitest";
import type { DayView } from "@shared/generated/cortex_schemas";
import views from "../../../../contracts/views.json";
import type { Press } from "../src/panel/between";
import { Panel } from "../src/panel/panel";
import type { Snapshot } from "../src/snapshot";
import { Uri } from "./editor/shapes";
import { SideBarView } from "./editor/webview";

const DAY = views.day["two Macs"] as unknown as DayView;

let snapshot: Snapshot;
let pressed: Press[];
let seen: boolean[];
let panel: Panel;
let side: SideBarView;

beforeEach(() => {
    snapshot = { standing: "up", day: DAY, suggestion: null };
    pressed = [];
    seen = [];
    panel = new Panel(Uri.file("/extension/out/panel") as never, () => snapshot, (press) => pressed.push(press), (on) => seen.push(on));
    side = new SideBarView();
    panel.resolveWebviewView(side.view);
});

const document = (): string => side.documents[0] ?? "";
const titles = (): unknown[] => side.received.map((message) => (message as { snapshot: Snapshot }).snapshot.day?.title ?? null);
const change = (title: string): void => {
    snapshot = { ...snapshot, day: { ...DAY, title } };
    panel.draw();
};

describe("the document", () => {
    it("is set once, and has nothing in it that could change", () => {
        side.says({ type: "ready" });
        for (const title of ["one", "two", "three"]) change(title);
        expect(side.documents).toHaveLength(1);
        expect(document()).not.toContain(DAY.title);
    });

    it("may load its own style, font and script, and nothing else", () => {
        const [, rules = ""] = /http-equiv="Content-Security-Policy" content="([^"]+)"/.exec(document()) ?? [];
        const nonce = /<script nonce="([^"]+)"/.exec(document())?.[1] ?? "";
        expect(rules.split("; ").sort()).toEqual([
            "default-src 'none'", "font-src https://files.example", `script-src 'nonce-${nonce}'`, "style-src https://files.example",
        ]);
        expect(nonce.length).toBeGreaterThanOrEqual(22);
        expect(side.options).toMatchObject({ enableScripts: true, localResourceRoots: [{ path: "/extension/out/panel" }] });
    });

    it("has a nonce of its own each time", () => {
        const other = new SideBarView();
        panel.resolveWebviewView(other.view);
        expect(other.documents[0]).not.toBe(document());
    });

    it("keeps to these rules itself", () => {
        expect(document()).not.toMatch(/<style|\sstyle=|\son\w+=|javascript:/i);
        expect([...document().matchAll(/<script\b[^>]*>([^<]*)/g)].map(([tag, inside]) => [tag.includes("nonce="), inside])).toEqual([[true, ""]]);
        const addresses = [...document().matchAll(/(?:src|href)="([^"]+)"/g)].map(([, address]) => address);
        expect(addresses).toEqual(["https://files.example/extension/out/panel/panel.css", "https://files.example/extension/out/panel/panel.js"]);
    });
});

describe("what there is to draw", () => {
    it("is sent when the page asks for it, and after every change", () => {
        expect(side.received).toEqual([]);
        side.says({ type: "ready" });
        change("two");
        expect(titles()).toEqual([DAY.title, "two"]);
        // That is how the page knows it from anything else that is sent to a window.
        expect(side.received.every((message) => (message as { type: string }).type === "picture")).toBe(true);
    });

    it("waits while nobody can see it, and is there when the page is back", () => {
        side.says({ type: "ready" });
        side.visible = false;
        for (const title of ["two", "three"]) change(title);
        expect(side.received).toHaveLength(1);
        side.visible = true;
        side.says({ type: "ready" });
        expect(titles()).toEqual([DAY.title, "three"]);
    });

    it("goes nowhere before the view was opened, or after it was taken away", () => {
        side.disposes();
        change("two");
        new Panel(Uri.file("/extension/out/panel") as never, () => snapshot, () => undefined, () => undefined).draw();
        expect(side.received).toEqual([]);
    });

    it("goes to the view that is there now, whenever the old one was taken away", () => {
        const other = new SideBarView();
        panel.resolveWebviewView(other.view);
        side.disposes();
        change("two");
        expect([side.received.length, other.received.length]).toEqual([0, 1]);
    });
});

it("says whether somebody can see it, for as long as it is the one that is there", () => {
    side.shows(false);
    side.shows(true);
    expect(seen).toEqual([true, false, true]);
    const other = new SideBarView();
    panel.resolveWebviewView(other.view);
    side.shows(false);
    side.disposes();
    expect(seen).toEqual([true, false, true, true]);
    other.disposes();
    expect(seen.at(-1)).toBe(false);
});

it("what somebody presses is passed on, that the page is ready is not", () => {
    side.says({ type: "ready" });
    side.says({ type: "app" });
    side.says({ type: "pick up", id: "file" });
    expect(pressed).toEqual([{ type: "app" }, { type: "pick up", id: "file" }]);
});
