// @vitest-environment happy-dom
import { expect, it, vi } from "vitest";
import { JUST_NOW_MS } from "@shared/ui/once";
import views from "../../../../contracts/views.json";

it("the page asks for its picture once, draws it and every one that follows, and tells what was pressed", async () => {
    const told: unknown[] = [];
    vi.stubGlobal("acquireVsCodeApi", () => ({ postMessage: (message: unknown) => told.push(message) }));
    const page = document.createElement("div");
    page.id = "app";
    document.body.append(page);
    await import("../src/panel/main");
    expect([told, page.innerHTML]).toEqual([[{ type: "ready" }], ""]);

    const show = (day: object): void => {
        window.dispatchEvent(new MessageEvent("message", { data: { type: "picture", snapshot: { standing: "up", day, suggestion: null } } }));
    };
    window.dispatchEvent(new MessageEvent("message", { data: { type: "something else" } }));
    show(views.day["two Macs"]);
    expect(page.querySelector("h1")?.textContent).toBe(views.day["two Macs"].title);
    show(views.day.paused);
    expect(page.querySelector("h1")?.textContent).toBe(views.day.paused.title);
    // What has only just come cannot be pressed yet. Whoever listens has heard it meanwhile.
    page.querySelector<HTMLElement>(".far")?.click();
    await new Promise((resolve) => { setTimeout(resolve, JUST_NOW_MS + 50); });
    page.querySelector<HTMLElement>(".far")?.click();
    expect(told).toEqual([{ type: "ready" }, { type: "app" }]);
    expect(document.querySelector("[role=status]")?.textContent).toBe(`${views.day.paused.quieted.title}.`);
});
