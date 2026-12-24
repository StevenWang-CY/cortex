/** "Erase everything": what is still to be found in the files of the browser's profile afterwards. */
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { afterAll, beforeAll, expect, it } from "vitest";
import { Browser, sleep } from "../support/browser";
import { Cortex } from "../support/cortex";
import { Web } from "../support/web";

const GOAL = "a-goal-that-is-nobodys-business", LECTURE = "https://developer.mozilla.org/en-US/docs/a-page-that-is-nobodys-business";

let web: Web, cortex: Cortex, browser: Browser;
beforeAll(async () => {
    web = await Web.open();
    cortex = new Cortex();
    await cortex.start();
    browser = await Browser.open({ cortex, web, kept: true });
    await cortex.until("IDENTIFY");
});
afterAll(async () => { await browser.close(); await web.close(); await cortex.stop(); });

/** The files of the extension's own store that have this in them. Chrome's history of the pages somebody was on is not ours. */
function filesWith(words: string): readonly string[] {
    const own = path.join(browser.folder, "Default", "Local Extension Settings", browser.id);
    return readdirSync(own).filter((file) => readFileSync(path.join(own, file)).includes(words));
}

it("is neither the goal nor a page, and the browser is still the same to Cortex", async () => {
    cortex.sendDay("two Macs", { title: GOAL });
    await browser.worker(`chrome.storage.local.set({ readings: { x: { url: "${LECTURE}" } } })`);
    await expect.poll(() => [filesWith(GOAL).length, filesWith("nobodys-business").length].every((count) => count > 0), { timeout: 10_000 }).toBe(true);
    const name = await browser.kept("cortex_client_instance_id_v1");

    cortex.change = { title: "Nothing yet today.", title_is_goal: false, recent_goals: [], pick_up: [] };
    cortex.say("FORGET_EVERYTHING", {}, { correlation_id: "ask_1" });
    expect((await cortex.until("FORGET_EVERYTHING")).payload).toEqual({ forgotten: true });
    await sleep(500);
    expect([filesWith(GOAL), filesWith("nobodys-business")]).toEqual([[], []]);
    expect(await browser.kept("cortex_client_instance_id_v1")).toBe(name);

    await browser.quit();
    expect(filesWith("nobodys-business")).toEqual([]);
});
