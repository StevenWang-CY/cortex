/** The app puts another build into the folder the browser has loaded the extension from, and says nothing about it. */
import { cpSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { arrives, Browser, BUILT, press, says, sleep } from "../support/browser";
import { Cortex } from "../support/cortex";
import { GOAL } from "../support/documents";
import { Web } from "../support/web";

const LETTER = "https://letter.test/";
const markOf = (folder: string) => (JSON.parse(readFileSync(path.join(folder, "build.json"), "utf8")) as { build: string }).build;

let web: Web, cortex: Cortex, folder: string, browser: Browser;
beforeAll(async () => { web = await Web.open(); });
afterAll(() => web.close());
beforeEach(async () => {
    folder = path.join(mkdtempSync(path.join(tmpdir(), "cortex-update-")), "extension");
    cortex = new Cortex();
    await cortex.start();
});
afterEach(async () => {
    await browser.close();
    await cortex.stop();
    rmSync(path.dirname(folder), { recursive: true, force: true });
});

/** The same extension as another build, with another mark in every script. Its worker says which one it is. */
function put(build: string): void {
    rmSync(folder, { recursive: true, force: true });
    cpSync(BUILT, folder, { recursive: true });
    for (const name of readdirSync(folder, { recursive: true, encoding: "utf8" })) {
        if (!/\.(?:js|json)$/.test(name)) continue;
        const file = path.join(folder, name), text = readFileSync(file, "utf8").replaceAll(markOf(BUILT), build);
        writeFileSync(file, name === "background.js" ? `globalThis.build = "${build}";\n${text}` : text);
    }
}

const FIRST = "a".repeat(16), SECOND = "b".repeat(16);
const running = () => browser.worker("globalThis.build");

describe("another build", () => {
    it("takes hold when the browser is started again", async () => {
        put(FIRST);
        browser = await Browser.open({ cortex, web, extension: folder, kept: true });
        await cortex.until("IDENTIFY");
        expect(await running()).toBe(FIRST);
        await browser.quit();
        put(SECOND);
        await browser.start("about:blank");
        await expect.poll(running, { timeout: 15_000 }).toBe(SECOND);
        const popup = await browser.page("popup.html");
        await says(popup, GOAL);
        // And it stays so. Nothing is loaded over and over again.
        const worker = await browser.whichWorker();
        await sleep(2_000);
        expect(await browser.whichWorker()).toBe(worker);
    });

    it("takes hold while the browser runs, as soon as the new Cortex is met, and costs nobody a tab", async () => {
        put(FIRST);
        browser = await Browser.open({ cortex, web, extension: folder, kept: true });
        await cortex.until("IDENTIFY");
        const popup = await browser.page("popup.html");
        await press(popup, "Stay on this");
        await press(popup, "Until I say");
        await says(popup, "Eleven sites wait until you let them through.");
        const page = await browser.page(LETTER);
        await page.click("#on");
        await arrives(page, /away\.html/);
        await cortex.stop();
        put(SECOND);
        await cortex.start();
        await expect.poll(running, { timeout: 20_000 }).toBe(SECOND);
        await expect.poll(() => browser.urls(), { timeout: 10_000 }).toContain(LETTER);
        // They still stay on it.
        await page.click("#on");
        await arrives(page, /away\.html/);
    });
});

/** What the released extension of an earlier version is like: other files, and much that it kept. */
function putOld(): void {
    mkdirSync(folder, { recursive: true });
    const { key } = JSON.parse(readFileSync(path.join(BUILT, "manifest.json"), "utf8")) as { key: string };
    writeFileSync(path.join(folder, "manifest.json"), JSON.stringify({
        manifest_version: 3, name: "Cortex", version: "0.0.1", key, permissions: ["alarms", "storage", "tabs"], background: { service_worker: "static/background/index.js" },
        chrome_url_overrides: { newtab: "newtab.html" },
    }));
    mkdirSync(path.join(folder, "static/background"), { recursive: true });
    writeFileSync(path.join(folder, "newtab.html"), "<title>Old</title>");
    writeFileSync(path.join(folder, "static/background/index.js"), `
        chrome.storage.local.set({ cortex_daily_stats: { yesterday: 7 }, cortex_activities: ["a page"], cortex_newtab_disabled: true, cortex_onboarded: true });
        chrome.alarms.create("cortex-keepalive", { periodInMinutes: 0.5 });
        chrome.runtime.onStartup.addListener(() => {});
    `);
}

it("what earlier versions kept about the person goes, and what they had chosen stays", async () => {
    putOld();
    browser = await Browser.open({ cortex, web, extension: folder, kept: true });
    await expect.poll(() => browser.kept("cortex_onboarded"), { timeout: 10_000 }).toBe(true);
    await browser.quit();
    put(FIRST);
    await browser.start("about:blank");
    await cortex.until("IDENTIFY");
    await expect.poll(() => browser.kept("tidied"), { timeout: 10_000 }).toBe(true);
    const kept = await browser.worker(`chrome.storage.local.get().then((all) => Object.keys(all).filter((name) => name.startsWith("cortex_")))`);
    expect([kept, await browser.kept("new_tab"), await browser.worker(`chrome.alarms.getAll().then((all) => all.map(({ name }) => name))`)]).toEqual([["cortex_client_instance_id_v1"], false, ["reach"]]);
});
