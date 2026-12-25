/**
 * Everything on a Mac that shows the day and is not the app itself: a browser with the extension in it,
 * and an editor with its own. Both are connected to a Cortex that really runs. What somebody does there
 * stands on the input, a line of JSON at a time, and each line gets an answer.
 *
 * `cortex/tests/together` starts it, and says what time it is.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { createInterface } from "node:readline";
import type { Page } from "playwright-core";
import type { Order as InTheEditor } from "../../../vscode_extension/test/together/orders";
import { Browser, press, sleep } from "../support/browser";
import { Web } from "../support/web";
import { noteComplaints, readComplaints } from "./complaints";
import { EditorBeside, type Place } from "./editor";
import { look } from "./look";
import { playTime } from "./time";

/** `on` is the name of a page: one that was opened under it, the `popup`, or the `panel` of the editor. */
type Order =
    | { readonly do: "time"; readonly ahead: number }
    | { readonly do: "tab"; readonly on: string; readonly address: string }
    | { readonly do: "newtab"; readonly on: string }
    /** As it comes when somebody presses the mark in the toolbar. */
    | { readonly do: "popup" }
    | { readonly do: "front"; readonly on: string }
    | { readonly do: "close"; readonly on: string }
    | { readonly do: "press"; readonly on: string; readonly words: string }
    /** Where the cursor stands, and then the key that ends it. */
    | { readonly do: "write"; readonly on: string; readonly text: string }
    | { readonly do: "look"; readonly on: string }
    | { readonly do: "browser" }
    | { readonly do: "editor"; readonly order: InTheEditor }
    | { readonly do: "complaints" }
    | { readonly do: "quit" };

const POPUP = { url: "popup.html", type: "popup", width: 376, height: 640 };

class Surfaces {
    private readonly pages = new Map<string, Page>();
    private readonly complaints: string[] = [];

    private constructor(private readonly web: Web, private readonly browser: Browser, private readonly editor: EditorBeside) {}

    static async open(place: Place, ahead: number): Promise<Surfaces> {
        const web = await Web.open();
        const file = path.join(place.home, "Library/Application Support/Cortex/key");
        // The native host starts and ends the app. Here that is a matter of whoever has started this.
        const wants = (what: "start" | "stop") => (): Promise<void> => {
            answer({ wants: what });
            return Promise.resolve();
        };
        const cortex = { get key() { return readFileSync(file, "utf8").trim(); }, running: false, start: wants("start"), stop: wants("stop") };
        const browser = await Browser.open({ cortex, web });
        await browser.worker(`(${String(playTime)})(${ahead})`);
        await browser.worker(`(${String(noteComplaints)})()`);
        await browser.context.addInitScript(playTime, ahead);
        return new Surfaces(web, browser, await EditorBeside.open(place, ahead));
    }

    async follow(order: Order): Promise<unknown> {
        const { browser, editor } = this;
        switch (order.do) {
            case "time": return this.moves(order.ahead);
            case "tab": return this.opens(order.on, await browser.page(order.address));
            case "newtab": return this.opens(order.on, await browser.newTab());
            case "popup": return this.opens("popup", await this.popup());
            case "front": return this.on(order.on).bringToFront();
            case "close":
                await this.on(order.on).close();
                return this.pages.delete(order.on);
            case "press": return this.presses(this.on(order.on), order.words);
            case "write":
                await this.on(order.on).keyboard.type(order.text);
                return this.on(order.on).keyboard.press("Enter");
            case "look": return this.on(order.on).evaluate(look);
            case "browser": return {
                tabs: (await browser.urls()).filter((address) => address.startsWith("http")),
                mark: await browser.worker("chrome.action.getTitle({})"),
                rev: await browser.worker("chrome.storage.local.get('day').then(({ day }) => day?.rev ?? -1)"),
            };
            case "editor": return editor.does(order.order);
            case "complaints": return [...this.complaints, ...editor.complaints, ...await browser.worker(`(${String(readComplaints)})()`) as string[]];
            case "quit":
                await editor.close();
                await browser.close();
                return this.web.close();
        }
    }

    private on(name: string): Page {
        const page = name === "panel" ? this.editor.panel : this.pages.get(name);
        if (!page) throw new Error(`there is no page ${name}`);
        return page;
    }

    private opens(name: string, page: Page): void {
        this.pages.set(name, page);
        page.on("pageerror", ({ message }) => { this.complaints.push(`${name}: ${message}`); });
        page.on("console", (said) => {
            const isOurs = page.url().startsWith("chrome-extension:");
            if (isOurs && ["error", "warning"].includes(said.type())) this.complaints.push(`${name}: ${said.text()}`);
        });
    }

    /** It lies over the window, which keeps its tab. */
    private async popup(): Promise<Page> {
        const [page] = await Promise.all([
            this.browser.context.waitForEvent("page"),
            this.browser.worker(`chrome.windows.create(${JSON.stringify(POPUP)}).then(() => true)`),
        ]);
        await page.waitForLoadState();
        // It has read what to draw. While the browser is busy with its disk that takes a moment, and never as long as this.
        await page.waitForFunction(() => document.getElementById("app")?.firstElementChild, undefined, { polling: 10, timeout: 3_000 });
        return page;
    }

    private async presses(page: Page, words: string): Promise<void> {
        await press(page, words);
        // They look at what comes of it, and the pointer does not rest on it.
        await page.mouse.move(2, 2).catch(() => undefined);
    }

    private async moves(ahead: number): Promise<void> {
        const { browser, editor } = this;
        const ours = browser.pages.filter((page) => page.url().startsWith("chrome-extension:"));
        await Promise.all([
            browser.worker(`(${String(playTime)})(${ahead})`), browser.context.addInitScript(playTime, ahead), editor.moves(ahead),
            // One of them may be closing at this moment.
            ...ours.map((page) => page.evaluate(playTime, ahead).catch(() => undefined)),
        ]);
    }
}

function answer(said: object): void {
    process.stdout.write(`${JSON.stringify(said)}\n`);
}

const { ahead, ...place } = JSON.parse(process.argv[2] ?? "") as Place & { readonly ahead: number };
const surfaces = await Surfaces.open(place, ahead);
answer({ up: true });

let turn: Promise<unknown> = Promise.resolve();
const input = createInterface({ input: process.stdin });
input.on("line", (line) => {
    const { id, ...order } = JSON.parse(line) as Order & { readonly id: number };
    turn = turn.then(async () => {
        try {
            answer({ id, done: await surfaces.follow(order) ?? null });
        } catch (error) {
            answer({ id, failed: String(error).slice(0, 1_500) });
        }
        if (order.do === "quit") process.exit(0);
    });
});
// Whoever has started it is gone.
input.on("close", () => { void turn.then(() => Promise.race([surfaces.follow({ do: "quit" }), sleep(5_000)])).finally(() => process.exit(0)); });
