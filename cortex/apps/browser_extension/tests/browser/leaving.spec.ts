/** Cortex opened a page, somebody was there, and then it is to be closed again. */
import { afterAll, afterEach, beforeAll, beforeEach, expect, it } from "vitest";
import type { Page } from "playwright-core";
import { arrives, Browser, sleep } from "../support/browser";
import { toDo, toUndo } from "../support/commands";
import { Cortex } from "../support/cortex";
import { Web } from "../support/web";

const FORM = "https://form.test/new", NEXT = "https://next.test/", GUIDE = "https://docs.parser.test/guide";

let web: Web, cortex: Cortex, browser: Browser, instance: string;
beforeAll(async () => {
    web = await Web.open();
    web.has(FORM, { title: "A form", body: `<textarea></textarea><script>addEventListener("beforeunload", (event) => event.preventDefault());</script>` });
});
afterAll(() => web.close());
beforeEach(async () => {
    cortex = new Cortex();
    await cortex.start();
    browser = await Browser.open({ cortex, web, kept: true });
    instance = String((await cortex.until("IDENTIFY")).payload.client_instance_id);
    await browser.page("https://example.org/mine");
});
afterEach(async () => { await browser.close(); await cortex.stop(); });

interface Receipt { readonly phase: string; readonly status: string; readonly error_code: string | null; readonly disposition: string | null; readonly verification_detail: string }
const receipts = () => cortex.said("INTERVENTION_RECEIPT").flatMap(({ payload }) => payload.receipts as Receipt[]);
type Command = Awaited<ReturnType<typeof toDo>>;

/** They agree to a page, and go there after so many milliseconds. */
async function goes(address: string, after: number): Promise<readonly [Command, Page]> {
    const command = await toDo({ id: "int_1", target: address, epoch: cortex.epoch });
    cortex.say("INTERVENTION_APPLY", command);
    await cortex.until("INTERVENTION_RECEIPT");
    await sleep(after);
    const site = new URL(address).origin;
    await expect.poll(() => browser.pages.some((page) => page.url().startsWith(site)), { timeout: 10_000 }).toBe(true);
    const page = browser.pages.find((one) => one.url().startsWith(site));
    if (!page) throw new Error("the page was not opened");
    await page.bringToFront();
    return [command, page];
}

async function types(form: Page): Promise<void> {
    await form.click("textarea");
    await form.keyboard.type("a long letter");
}

/** The answer to an undo. */
async function undone(command: Command, how: Parameters<typeof toUndo>[2] = {}): Promise<Receipt | undefined> {
    const { length } = receipts();
    cortex.say("INTERVENTION_RESTORE", toUndo(command, instance, how));
    await expect.poll(() => receipts().length, { timeout: 15_000 }).toBeGreaterThan(length);
    return receipts().at(-1);
}

it("the page asks them, nobody else has to wait, and what they typed is never lost", async () => {
    const [command, form] = await goes(FORM, 1_500);
    await types(form);
    // Playwright would answer the question for them.
    await browser.leave();

    cortex.say("INTERVENTION_RESTORE", toUndo(command, instance));
    cortex.say("SETTINGS_SYNC", { execution_mode: "authorized", minimum_consent_revision: 4 });
    await expect.poll(() => browser.kept("allowed"), { timeout: 3_000 }).toMatchObject({ consent: 4 });
    cortex.say("INTERVENTION_APPLY", await toDo({ id: "int_2", target: NEXT, epoch: cortex.epoch, consent: 4 }));
    await expect.poll(receipts, { timeout: 15_000 }).toMatchObject([
        { phase: "apply", status: "succeeded" }, { phase: "restore", status: "failed", error_code: "page_asks" }, { phase: "apply", status: "succeeded" },
    ]);
    // Cortex repeats the undo by itself. Nobody has answered the question yet.
    expect(await undone(command)).toMatchObject({ phase: "restore", error_code: "page_asks" });
    // Undo is pressed once more, while the question is still there.
    expect(await undone(command, { id: "undo-2" })).toMatchObject({ phase: "restore", disposition: "left" });
    expect(await browser.urls()).toEqual(expect.arrayContaining([FORM, NEXT]));
});

it.each([
    ["the browser dates their visit", "https://example.org/other"],
    // From then on it takes its window for hidden: see `kept` in `support/browser.ts`.
    ["it does not, because one of our pages was open", "setup.html"],
])("what they typed is not lost either once they have gone back to their own tab, however soon they were there: %s", async (_, open) => {
    await browser.page(open);
    const [command, form] = await goes(FORM, 1_500);
    await types(form);
    await browser.pages.find((page) => page.url().includes("example.org"))?.bringToFront();
    await sleep(300);
    // Nobody has asked for this one, for example because Cortex may no longer open pages.
    expect(await undone(command, { reason: "startup_recovery" })).toMatchObject({ disposition: "left", verification_detail: "You have used this tab since" });
    expect(await form.inputValue("textarea")).toBe("a long letter");
});

it("the page they only read, and left again, is closed if they ask for it", async () => {
    const [command] = await goes("https://docs.parser.test/reading", 500);
    await sleep(1_000);
    await browser.pages.find((page) => page.url().includes("example.org"))?.bringToFront();
    expect(await undone(command)).toMatchObject({ disposition: "undone" });
});

it.each<[string, Parameters<Web["has"]>[1], string]>([
    ["the site adds a slash", { sendsTo: `${GUIDE}/` }, `${GUIDE}/`],
    ["the page chooses their language", { body: `<script>location.replace("/en/latest/guide");</script>` }, "https://docs.parser.test/en/latest/guide"],
    ["the page writes into its address while it loads", { body: `<script>history.replaceState(null, "", "?sei=1");</script>` }, `${GUIDE}?sei=1`],
])("a page is closed if they ask for it three seconds later, although its address is another one by then: %s", async (_, answer, there) => {
    web.has(GUIDE, answer);
    const [command, page] = await goes(GUIDE, 200);
    await arrives(page, there);
    await sleep(3_000);
    expect(await undone(command)).toMatchObject({ disposition: "undone", verification_detail: "The tab is closed again" });
    expect(await browser.urls()).not.toContain(there);
});

it("a page they have gone on from is theirs, even if they ask for it", async () => {
    web.has(GUIDE, { body: `<a href="/join">join</a>` });
    const [command, page] = await goes(GUIDE, 200);
    await page.click("a");
    await arrives(page, "https://docs.parser.test/join");
    await sleep(300);
    expect(await undone(command)).toMatchObject({ disposition: "left", verification_detail: "You have used this tab since" });
    expect(await browser.urls()).toContain("https://docs.parser.test/join");
});
