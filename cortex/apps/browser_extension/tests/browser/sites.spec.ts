/** Our scripts on the learning sites, in a real browser. The sites are played by this machine. */
import type { CDPSession, Page } from "playwright-core";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { Browser } from "../support/browser";
import { Cortex } from "../support/cortex";
import { Web } from "../support/web";

const DOCS = "https://developer.mozilla.org/en-US/docs/Web/API", GUIDE = "https://requests.readthedocs.io/en/latest/";
const PROBLEM = "https://leetcode.com/problems/two-sum/";

/** Written in the old way, without saying what kind of document it is. */
const TALL = `<div style="height: 5000px">A long page</div>`;
/** As far as anybody knows from outside: the site does not let programs look at it. */
const EDITOR = `<div class="text-title-large"><a href="#">1. Two Sum</a></div><a href="/tag/array/">Array</a>
    <div class="view-lines"><div class="view-line">secret = 1</div></div>
    <button data-e2e-locator="console-submit-button">Submit</button><div id="result"></div><div id="history"></div>`;

let web: Web, cortex: Cortex, browser: Browser;
beforeAll(async () => {
    web = await Web.open();
    web.has(DOCS, { title: "Web APIs | MDN", body: TALL });
    web.has(GUIDE, { title: "Requests", body: TALL });
    web.has(PROBLEM, { title: "Two Sum - LeetCode", body: EDITOR });
});
afterAll(() => web.close());
beforeEach(async () => {
    cortex = new Cortex();
    await cortex.start();
    browser = await Browser.open({ cortex, web });
    await browser.finds("up");
    await (await browser.setup()).close();
});
afterEach(async () => { await browser.close(); await cortex.stop(); });

interface Kept { readonly title: string; readonly url: string; readonly furthest: number }
const readings = async (): Promise<Kept[]> => Object.values(await browser.kept("readings") as Record<string, Kept> | null ?? {});

/** Say something in the place where our script runs on somebody else's page. */
async function inOurScript(page: Page, expression: string): Promise<unknown> {
    const devtools: CDPSession = await page.context().newCDPSession(page);
    const place = new Promise<number>((resolve) => {
        devtools.on("Runtime.executionContextCreated", ({ context: { id, name } }) => { if (name === "Cortex") resolve(id); });
    });
    await devtools.send("Runtime.enable");
    const { result } = await devtools.send("Runtime.evaluate", { expression, contextId: await place, awaitPromise: true, returnByValue: true });
    return result.value;
}

describe("on a learning site", () => {
    it("the place on a page is kept when the site goes on to another without loading anew", async () => {
        const page = await browser.page(DOCS);
        await page.evaluate(() => { scrollTo(0, document.documentElement.scrollHeight / 2); });
        await page.waitForTimeout(6_000);
        await page.evaluate(() => { history.pushState(null, "", "/en-US/docs/Web/CSS"); });
        await expect.poll(readings, { timeout: 10_000 }).toMatchObject([{ title: "Web APIs", url: DOCS }]);
        expect((await readings())[0]?.furthest).toBeGreaterThan(20);
    });

    it("a site that writes the place into its address with every line is not heard more often for it", async () => {
        const page = await browser.page(GUIDE);
        await page.evaluate(() => { scrollTo(0, 2_000); });
        await page.waitForTimeout(5_500);
        await browser.worker("chrome.storage.onChanged.addListener((changes) => { if (changes.readings) globalThis.written = (globalThis.written ?? 0) + 1; })");
        await page.evaluate(async () => {
            for (let line = 0; line < 100; line += 1) {
                history.replaceState(null, "", `#line-${line}`);
                await new Promise((resolve) => { setTimeout(resolve, 20); });
            }
        });
        expect(await browser.worker("globalThis.written ?? 0")).toBe(0);
    });

    it("nothing of ours can be seen or read", async () => {
        const page = await browser.page(DOCS);
        expect(await page.evaluate(() => [document.body.children.length, document.documentElement.outerHTML.toLowerCase().includes("cortex")])).toEqual([1, false]);
        expect(await inOurScript(page, `chrome.storage.local.get(null).then(JSON.stringify, String)`)).toMatch(/not allowed/);
        expect(await inOurScript(page, `Promise.resolve().then(() => chrome.storage.session.get(null)).then(JSON.stringify, String)`)).not.toMatch(/0123456789abcdef/);
    });

    it("a page cannot press anything, even with our own script's voice, and speaks for no other site", async () => {
        const page = await browser.page(DOCS);
        expect(await inOurScript(page, `chrome.runtime.sendMessage({ type: "pause", act: { kind: "pause" } })`)).toBe(false);
        expect(await inOurScript(page, `chrome.runtime.sendMessage({ type: "stop" })`)).toBe(false);
        const reading = { site: "mdn", what: "article", title: "Log in to go on", url: "https://evil.test/login-to-continue", place: { kind: "open" }, seconds: 60, since: Date.now() };
        await inOurScript(page, `chrome.runtime.sendMessage({ type: "reading", reading: ${JSON.stringify(reading)} })`);
        await inOurScript(page, `chrome.runtime.sendMessage({ type: "reading", reading: ${JSON.stringify({ ...reading, url: DOCS })} })`);
        await expect.poll(readings, { timeout: 10_000 }).toMatchObject([{ url: DOCS }]);
        expect(await readings()).toHaveLength(1);
        expect([cortex.said("PAUSE_ACT"), cortex.running]).toEqual([[], true]);
    });
});

describe("on a problem", () => {
    const heard = () => cortex.said("LEETCODE_CONTEXT_UPDATE");

    it("Cortex hears how submissions were judged, and nothing of the code or of earlier ones", async () => {
        const page = await browser.page(PROBLEM);
        const put = (where: string, text: string) => page.evaluate(([id, says]) => {
            const place = document.getElementById(id ?? "");
            if (place) place.innerHTML = says ? `<span data-e2e-locator="submission-result">${says}</span>` : "";
        }, [where, text]);
        for (let look = 0; look < 3; look += 1) {
            await put("history", "Wrong Answer");
            await page.waitForTimeout(700);
            await put("history", "");
            await page.waitForTimeout(300);
        }
        await cortex.until("LEETCODE_CONTEXT_UPDATE");
        expect(heard().at(-1)?.payload).toMatchObject({ problem_id: "two-sum", title: "1. Two Sum", tags: ["Array"], wrong_answer_count: 0, last_submission_result: null });

        const before = heard().length;
        await page.getByRole("button", { name: "Submit" }).click();
        await page.waitForTimeout(700);
        await put("result", "Wrong Answer");
        await cortex.until("LEETCODE_CONTEXT_UPDATE", before + 1);
        expect(heard()[before]?.payload).toMatchObject({ wrong_answer_count: 1, last_submission_result: "Wrong Answer", accepted: false });
        expect(JSON.stringify(cortex.heard)).not.toContain("secret");
    });

    it("no more is said after ten problems than after one", async () => {
        const page = await browser.page(PROBLEM);
        for (let count = 1; count <= 10; count += 1) {
            await page.evaluate((name) => { history.pushState(null, "", `/problems/${name}/`); }, `problem-${count}`);
            await page.waitForTimeout(100);
        }
        await cortex.until("LEETCODE_CONTEXT_UPDATE");
        await page.waitForTimeout(12_000);
        expect(new Set(heard().map(({ payload }) => payload.problem_id))).toEqual(new Set(["problem-10"]));
        expect(heard().length).toBeLessThanOrEqual(2);
    }, 60_000);
});

it("a script that has lost its extension says nothing any more, and has no clock", async () => {
    const page = await browser.page(PROBLEM);
    await cortex.until("LEETCODE_CONTEXT_UPDATE", 1, 15_000);
    await browser.worker("setTimeout(() => chrome.runtime.reload(), 50)");
    await page.waitForTimeout(12_000);
    // Whatever still runs there is counted now, over a whole round of its clock.
    const devtools = await page.context().newCDPSession(page);
    let fired = 0;
    devtools.on("Tracing.dataCollected", ({ value }) => { fired += (value as unknown as { name: string }[]).filter(({ name }) => name === "TimerFire").length; });
    const over = new Promise((resolve) => { devtools.once("Tracing.tracingComplete", resolve); });
    await devtools.send("Tracing.start", { transferMode: "ReportEvents", traceConfig: { includedCategories: ["devtools.timeline"] } });
    await page.waitForTimeout(11_000);
    await devtools.send("Tracing.end");
    await over;
    expect(fired).toBe(0);
}, 90_000);
