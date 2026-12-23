import { beforeEach, expect, it } from "vitest";
import { browser, self } from "../../worker/connection/self";
import { Chrome } from "../support/chrome";

let chrome: Chrome;
beforeEach(() => { chrome = Chrome.install(); });

it("has one name for good", async () => {
    const { client_instance_id: name } = await self();
    expect(name).toMatch(/^browser_[0-9a-f-]{36}$/);
    chrome.session.clear();
    expect((await self()).client_instance_id).toBe(name);
});

it("keeps the name earlier versions gave it, because changes were made under it", async () => {
    await chrome.local.set({ cortex_client_instance_id_v1: "browser_0123-abcd" });
    expect((await self()).client_instance_id).toBe("browser_0123-abcd");
});

it.each(["", "short", "with a space in it", 7, null])("does not keep %j as a name", async (damaged) => {
    await chrome.local.set({ cortex_client_instance_id_v1: damaged });
    expect((await self()).client_instance_id).toMatch(/^browser_/);
});

it.each([
    ["edge", { userAgentData: { brands: [{ brand: "Chromium" }, { brand: "Microsoft Edge" }] } }],
    ["edge", { userAgent: "Mozilla/5.0 Chrome/148.0.0.0 Safari/537.36 Edg/148.0.0.0" }],
    ["chrome", { userAgentData: { brands: [{ brand: "Chromium" }, { brand: "Google Chrome" }] } }],
    ["chrome", {}],
] as const)("knows that it is in %s", (name, about) => {
    expect(browser(about)).toBe(name);
});
