/** Cortex opened a page, somebody has typed something into it, and then it is to be closed again. */
import { afterAll, afterEach, beforeAll, beforeEach, expect, it } from "vitest";
import { Browser, sleep } from "../support/browser";
import { toDo, toUndo } from "../support/commands";
import { Cortex } from "../support/cortex";
import { Web } from "../support/web";

const FORM = "https://form.test/new", NEXT = "https://next.test/";

let web: Web, cortex: Cortex, browser: Browser;
beforeAll(async () => {
    web = await Web.open();
    web.has(FORM, { title: "A form", body: `<textarea></textarea><script>addEventListener("beforeunload", (event) => event.preventDefault());</script>` });
});
afterAll(() => web.close());
beforeEach(async () => {
    cortex = new Cortex();
    await cortex.start();
    browser = await Browser.open({ cortex, web });
    await cortex.until("IDENTIFY");
    await (await browser.setup()).close();
});
afterEach(async () => { await browser.close(); await cortex.stop(); });

const receipts = () => cortex.said("INTERVENTION_RECEIPT").flatMap(({ payload }) => payload.receipts as { phase: string; status: string; error_code: string | null; disposition: string | null }[]);

it("the page asks them, nobody else has to wait, and what they typed is never lost", async () => {
    const instance = String((await cortex.until("IDENTIFY")).payload.client_instance_id);
    const command = await toDo({ id: "int_1", target: FORM, epoch: cortex.epoch });
    cortex.say("INTERVENTION_APPLY", command);
    await cortex.until("INTERVENTION_RECEIPT");
    await expect.poll(() => browser.pages.some((page) => page.url() === FORM), { timeout: 10_000 }).toBe(true);
    const form = browser.pages.find((page) => page.url() === FORM);
    // A tab counts as one that was only just opened for five seconds.
    await sleep(5_500);
    await form?.bringToFront();
    await form?.click("textarea");
    await form?.keyboard.type("a long letter");
    // Playwright would answer the question for them.
    await browser.leave();

    cortex.say("INTERVENTION_RESTORE", toUndo(command, instance));
    cortex.say("SETTINGS_SYNC", { execution_mode: "authorized", minimum_consent_revision: 4 });
    await expect.poll(() => browser.kept("allowed"), { timeout: 3_000 }).toMatchObject({ consent: 4 });
    cortex.say("INTERVENTION_APPLY", await toDo({ id: "int_2", target: NEXT, epoch: cortex.epoch, consent: 4 }));
    await expect.poll(receipts, { timeout: 15_000 }).toMatchObject([
        { phase: "apply", status: "succeeded" }, { phase: "restore", status: "failed", error_code: "page_asks" }, { phase: "apply", status: "succeeded" },
    ]);
    // Undo is pressed once more, while the question is still there.
    cortex.say("INTERVENTION_RESTORE", toUndo(command, instance, { id: "undo-2" }));
    await expect.poll(() => receipts().at(-1), { timeout: 10_000 }).toMatchObject({ phase: "restore", disposition: "left" });
    expect(await browser.urls()).toEqual(expect.arrayContaining([FORM, NEXT]));
});
