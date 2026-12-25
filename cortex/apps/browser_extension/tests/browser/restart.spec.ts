/** The browser is quit and started again with the pages of the last time, while Cortex runs all along. */
import { afterAll, afterEach, beforeAll, beforeEach, expect, it } from "vitest";
import { arrives, Browser, press, says, sleep, textOf } from "../support/browser";
import { toDo, toUndo } from "../support/commands";
import { Cortex } from "../support/cortex";
import { GOAL } from "../support/documents";
import { Web } from "../support/web";

const LETTER = "https://letter.test/", LECTURE = "https://www.youtube.com/watch?v=1";
const PAGE = "https://docs.parser.test/split", LATEST = "https://docs.parser.test/en/latest/split.html";

let web: Web, cortex: Cortex, browser: Browser;
beforeAll(async () => { web = await Web.open(); });
afterAll(() => web.close());
beforeEach(async () => {
    cortex = new Cortex();
    await cortex.start();
    browser = await Browser.open({ cortex, web, kept: true });
    await cortex.until("IDENTIFY");
});
afterEach(async () => { await browser.close(); await cortex.stop(); });

/** Quit, start, and greet Cortex. */
async function again(...pages: readonly string[]): Promise<void> {
    const before = cortex.said("IDENTIFY").length;
    await browser.quit();
    await browser.start(...pages);
    await cortex.until("IDENTIFY", before + 1);
}

it.each([["address", LATEST], ["domain", "https://library.test/paper/7"]])("a page that Cortex opened stays, and that is what is said, although the site had sent it on to another %s", async (_, there) => {
    web.has(PAGE, { sendsTo: there });
    const command = await toDo({ id: "int_1", target: PAGE, epoch: cortex.epoch });
    cortex.say("INTERVENTION_APPLY", command);
    await cortex.until("INTERVENTION_RECEIPT");
    await expect.poll(() => browser.urls(), { timeout: 10_000 }).toContain(there);
    await again();
    cortex.say("INTERVENTION_RESTORE", toUndo(command, String(cortex.said("IDENTIFY").at(-1)?.payload.client_instance_id)));
    await expect.poll(() => cortex.said("INTERVENTION_RECEIPT").at(-1)?.payload.receipts, { timeout: 10_000 }).toMatchObject([
        { phase: "restore", disposition: "left", verification_detail: "The browser was started anew since, and this tab could be your own" },
    ]);
    expect(await browser.urls()).toContain(there);
});

it("our page still stands where a site has to wait: nothing goes on by itself, and no tab is lost", async () => {
    const popup = await browser.page("popup.html");
    await press(popup, "Stay on this");
    await press(popup, "Until I say");
    await says(popup, "Eleven sites wait until you let them through.");
    await popup.close();
    for (let tab = 0; tab < 2; tab += 1) {
        const page = await browser.page(LETTER);
        await page.click("#on");
        await arrives(page, /away\.html/);
    }
    const asked = () => web.asked.filter((address) => address === LECTURE).length;
    const before = asked();
    await again();
    await sleep(1_500);
    expect([(await browser.urls()).filter((url) => url.includes("away.html")).length, asked()]).toEqual([2, before]);
    // And there is a way on, and a way back, as before.
    const page = browser.pages.find((one) => one.url().includes("away.html"));
    if (!page) throw new Error("our page is gone");
    expect(await textOf(page)).toContain("YouTube can wait. You asked Cortex to say so.");
    await press(page, "Go back");
    await arrives(page, LETTER);
});

it("nobody who looks on reads anything in the first new tab, not for a moment, and nobody claims that Cortex is on its way", async () => {
    cortex.day = "screen shared";
    cortex.sendDay();
    await expect.poll(async () => (await browser.snapshot())?.hide_words, { timeout: 10_000 }).toBe(true);
    for (let time = 0; time < 2; time += 1) {
        const before = cortex.said("IDENTIFY").length;
        await browser.quit();
        const [seen] = await Promise.all([
            sleep(300).then(() => browser.readsOn("newtab.html", 3_000)),
            browser.start(`chrome-extension://${browser.id}/newtab.html`),
        ]);
        await cortex.until("IDENTIFY", before + 1);
        const read = seen.join("\n");
        expect(read).toContain("Pause");
        expect(read).not.toMatch(/failing parser test|MacBook|Mac Studio|Starting Cortex/);
    }
});

it("the words are there as soon as Cortex has spoken", async () => {
    await again(`chrome-extension://${browser.id}/newtab.html`);
    const page = browser.pages.find((one) => one.url().includes("newtab.html"));
    if (!page) throw new Error("there is no new tab");
    await says(page, GOAL);
});
