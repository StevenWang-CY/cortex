/** What only time can show: whether the worker is still there when nobody has said anything for a while. Nobody looks at this browser. */
import { afterAll, afterEach, beforeAll, beforeEach, expect, it } from "vitest";
import { Browser, sleep } from "../support/browser";
import { Cortex } from "../support/cortex";
import { Web } from "../support/web";

/** Chrome ends a worker that has had nothing to do for thirty seconds. */
const LONGER_MS = 45_000;

let web: Web, cortex: Cortex, browser: Browser;
beforeAll(async () => { web = await Web.open(); });
afterAll(() => web.close());
beforeEach(async () => {
    cortex = new Cortex();
    await cortex.start();
    browser = await Browser.open({ cortex, web, kept: true });
    await cortex.until("IDENTIFY");
    await browser.quit();
    cortex.heard.length = 0;
    cortex.lost = 0;
    await browser.startUnwatched("about:blank");
    await cortex.until("IDENTIFY");
});
afterEach(async () => { await browser.close(); await cortex.stop(); });

it("the line stays open while nobody says anything", async () => {
    await sleep(LONGER_MS);
    expect(cortex.lost).toBe(0);
    cortex.say("CONTEXT_REQUEST", {}, { correlation_id: "after-a-while" });
    await cortex.until("CONTEXT_RESPONSE", 1, 5_000);
}, 90_000);

it("Cortex is found again after it was gone for so long that the worker fell asleep", async () => {
    await cortex.stop();
    await sleep(LONGER_MS);
    await cortex.start();
    // Chrome allows an alarm every half minute, and that is how long it may take.
    await cortex.until("IDENTIFY", 2, 45_000);
}, 120_000);
