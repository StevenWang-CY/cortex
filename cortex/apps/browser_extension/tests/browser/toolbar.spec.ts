/**
 * The popup as Chrome shows it, below its button in the toolbar. Chrome gives it
 * 600 pixels at most, and lets no link in it go anywhere by itself. Playwright
 * does not know such windows, so this speaks to the browser directly.
 */
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { WebSocket } from "ws";
import { JUST_NOW_MS } from "@shared/ui/once";
import { Browser, sleep } from "../support/browser";
import { Cortex } from "../support/cortex";
import { GOAL } from "../support/documents";
import { Web } from "../support/web";

let web: Web, cortex: Cortex, browser: Browser;
beforeAll(async () => { web = await Web.open(); });
afterAll(() => web.close());
beforeEach(async () => {
    cortex = new Cortex();
    await cortex.start();
    browser = await Browser.open({ cortex, web });
    await browser.finds("up");
    // It wants a window with a page in it.
    await (await browser.setup()).close();
    await browser.page("newtab.html");
});
afterEach(async () => { await browser.close(); await cortex.stop(); });

class Popup {
    private count = 0;
    private constructor(private readonly line: WebSocket) {}

    static async open(): Promise<Popup> {
        await browser.worker("chrome.action.openPopup()");
        const port = await browser.port();
        for (let tries = 0; tries < 50; tries += 1) {
            const pages = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json() as { url: string; webSocketDebuggerUrl: string }[];
            const found = pages.find(({ url }) => url.endsWith("/popup.html"));
            if (found) {
                const line = new WebSocket(found.webSocketDebuggerUrl);
                await new Promise((resolve) => { line.once("open", resolve); });
                return new Popup(line);
            }
            await sleep(100);
        }
        throw new Error("Chrome did not show the popup");
    }

    evaluate<Result>(what: () => Result): Promise<Result> {
        const id = this.count += 1;
        return new Promise((resolve, reject) => {
            const take = (data: unknown): void => {
                const answer = JSON.parse(String(data)) as { id?: number; result?: { result: { value: Result }; exceptionDetails?: object } };
                if (answer.id !== id) return;
                this.line.off("message", take);
                if (answer.result?.exceptionDetails) reject(new Error(JSON.stringify(answer.result.exceptionDetails)));
                else resolve(answer.result?.result.value as Result);
            };
            this.line.on("message", take);
            this.line.once("close", () => { reject(new Error("the popup is closed")); });
            this.line.send(JSON.stringify({ id, method: "Runtime.evaluate", params: { expression: `(${String(what)})()`, returnByValue: true, awaitPromise: true, userGesture: true } }));
        });
    }

    /** They read what is there. Before that nothing can be pressed that has only just come. */
    async read(): Promise<void> {
        await this.evaluate(() => document.querySelector("button")?.textContent);
        await sleep(JUST_NOW_MS + 50);
    }

    async close(): Promise<void> {
        await this.evaluate(() => { close(); }).catch(() => undefined);
        this.line.close();
    }
}

const size = () => ({
    width: innerWidth, height: innerHeight, needs: document.documentElement.scrollHeight, wide: document.documentElement.scrollWidth,
});

describe("below the toolbar", () => {
    it.each([["at rest", null], ["with a suggestion", "proposed"], ["with the longest one", "long"], ["after it", "done"], ["with the longest goal", null]])("everything is there without scrolling: %s", async (state, suggestion) => {
        const title = state === "with the longest goal" ? "把分布式系统那一章写完".repeat(19).slice(0, 200) : GOAL;
        cortex.change = { title };
        cortex.sendDay();
        if (suggestion) cortex.suggest(suggestion);
        await sleep(500);
        const popup = await Popup.open();
        await expect.poll(async () => (await popup.evaluate(size)).width, { timeout: 10_000 }).toBe(360);
        await expect.poll(async () => { const { height, needs } = await popup.evaluate(size); return needs - height; }, { timeout: 10_000 }).toBe(0);
        expect(await popup.evaluate(() => document.querySelector("h1")?.textContent)).toBe(suggestion ? "Cortex suggests" : title);
        await popup.close();
    });

    it("a page to carry on with opens in a tab", async () => {
        const popup = await Popup.open();
        const [page] = await Promise.all([
            browser.context.waitForEvent("page"),
            // It closes as soon as the tab is there, and says nothing more.
            popup.read().then(() => popup.evaluate(() => { document.querySelector<HTMLElement>(".rows a")?.click(); })).catch(() => undefined),
        ]);
        await expect.poll(() => page.url(), { timeout: 10_000 }).toMatch(/time-clocks\.pdf/);
    });

    it("a press reaches Cortex", async () => {
        const popup = await Popup.open();
        await popup.read();
        await popup.evaluate(() => { [...document.querySelectorAll("button")].find((button) => button.textContent === "Pause")?.click(); });
        await popup.read();
        await popup.evaluate(() => { [...document.querySelectorAll("button")].find((button) => button.textContent === "15 min")?.click(); });
        expect((await cortex.until("PAUSE_ACT")).payload).toEqual({ kind: "pause", minutes: 15 });
        await popup.close();
    });
});
