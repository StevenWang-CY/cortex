/** The extension as people have it, in a real browser, from the first start to the last. */
import type { Page } from "playwright-core";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { arrives, back, Browser, buttonsOn, press, says, textOf } from "../support/browser";
import { ID } from "../support/chrome";
import { Cortex } from "../support/cortex";
import { dayNamed, FILE, GOAL, QUESTION } from "../support/documents";
import { Web } from "../support/web";

const LETTER = "https://letter.test/", ESSAY = "https://essay.test/", TARGET = "https://docs.parser.test/split";
const LECTURE = "https://www.youtube.com/watch?v=1", ANOTHER = "https://www.youtube.com/watch?v=2";

let web: Web;
beforeAll(async () => { web = await Web.open(); });
afterAll(() => web.close());

/** The button that stands out on a suggestion, however Cortex calls it at the moment. */
const pressMain = async (page: Page, cortex: Cortex, phase: string) => {
    await expect.poll(() => cortex.suggestion?.phase, { timeout: 10_000 }).toBe(phase);
    await press(page, cortex.suggestion?.main?.label ?? "");
};

describe("with Cortex running", () => {
    let cortex: Cortex, browser: Browser;

    beforeEach(async () => {
        cortex = new Cortex();
        cortex.target = TARGET;
        await cortex.start();
        browser = await Browser.open({ cortex, web });
        await cortex.until("IDENTIFY");
        await (await browser.setup()).close();
    });
    afterEach(async () => { await browser.close(); await cortex.stop(); });

    it("introduces itself before it says anything else", () => {
        expect(cortex.heard.slice(0, 3).map((frame) => frame.type)).toEqual(["AUTH", "AUTH_PROOF", "IDENTIFY"]);
        expect(cortex.heard.map((frame) => frame.sequence)).toEqual(cortex.heard.map((_, index) => index + 1));
    });

    it("does what was agreed to, says so, and takes it back", async () => {
        const popup = await browser.page("popup.html");
        cortex.suggest("proposed");
        const shown = cortex.suggestion;
        await pressMain(popup, cortex, "proposed");
        const { payload: act } = await cortex.until("SUGGESTION_ACT");
        expect(act).toMatchObject({ id: shown?.id, act: "do", manifest_sha256: shown?.manifest_sha256, step_ids: shown?.step_ids });

        const { payload: made } = await cortex.until("INTERVENTION_RECEIPT");
        expect(made.receipts).toMatchObject([{ phase: "apply", status: "succeeded", verification: "verified" }]);
        await expect.poll(() => browser.urls(), { timeout: 10_000 }).toContain(TARGET);
        await says(popup, cortex.suggestion?.title ?? "");

        await pressMain(popup, cortex, "done");
        const { payload: undone } = await cortex.until("INTERVENTION_RECEIPT", 2);
        expect(undone.receipts).toMatchObject([{ phase: "restore", status: "succeeded" }]);
        expect(await browser.urls()).not.toContain(TARGET);
        await says(popup, "Undone.");
    });

    it("takes back a change that was made before the worker went to sleep", async () => {
        const popup = await browser.page("popup.html");
        cortex.suggest("proposed");
        await pressMain(popup, cortex, "proposed");
        await cortex.until("INTERVENTION_RECEIPT");
        await popup.close();

        await browser.sleep();
        const again = await browser.page("popup.html");
        await cortex.until("IDENTIFY", 2);
        await pressMain(again, cortex, "done");
        const { payload } = await cortex.until("INTERVENTION_RECEIPT", 2);
        expect(payload.receipts).toMatchObject([{ phase: "restore", status: "succeeded" }]);
        expect(await browser.urls()).not.toContain(TARGET);
    });

    it("pauses and resumes, and says so on every page at once", async () => {
        const popup = await browser.page("popup.html");
        const tab = await browser.page("newtab.html");
        await press(popup, "Pause");
        await press(popup, "1 hour");
        expect((await cortex.until("PAUSE_ACT")).payload).toEqual({ kind: "pause", minutes: 60 });
        await says(popup, "Paused until 16:32.");
        await says(tab, "Paused until 16:32.");
        await press(tab, "Resume");
        expect((await cortex.until("PAUSE_ACT", 2)).payload).toEqual({ kind: "resume" });
        await says(popup, GOAL);
    });

    it("can be paused again after a pause has ended by itself", async () => {
        const tab = await browser.page("newtab.html");
        await press(tab, "Pause");
        await press(tab, "15 min");
        await says(tab, "Paused until 16:32.");
        cortex.sendDay("two Macs");
        await press(tab, "Pause");
        await press(tab, "15 min");
        await cortex.until("PAUSE_ACT", 2);
    });

    it("takes a goal where the goal stands", async () => {
        const popup = await browser.page("popup.html");
        await press(popup, GOAL);
        await popup.getByRole("textbox").fill("  write chapter two ");
        await popup.keyboard.press("Enter");
        expect((await cortex.until("GOAL_SET")).payload).toEqual({ title: "write chapter two" });
        await says(popup, "write chapter two");
    });

    it("carries on with one thing or with all of them", async () => {
        const tab = await browser.page("newtab.html");
        await press(tab, /test_parser\.py/);
        expect((await cortex.until("PICK_UP_ACT")).payload).toMatchObject({ ids: ["file"] });
        // What comes of it is a suggestion. Before that, nothing is asked for twice.
        cortex.suggest("done");
        await expect.poll(async () => (await browser.snapshot())?.suggestion, { timeout: 10_000 }).toMatchObject({ phase: "done" });
        await press(tab, "Continue here");
        expect((await cortex.until("PICK_UP_ACT", 2)).payload).toMatchObject({ ids: ["file", "paper", "talk"] });
        await expect(tab.getByRole("link", { name: /Time, Clocks/ }).getAttribute("href")).resolves.toMatch(/^https:/);
    });

    it("brings the window of Cortex forward", async () => {
        const popup = await browser.page("popup.html");
        await press(popup, "Open Cortex");
        await expect.poll(() => browser.asked.at(-1), { timeout: 10_000 }).toBe("raise_dashboard");
        expect(browser.asked).not.toContain("launch");
    });

    describe("while somebody wants to stay on something", () => {
        let popup: Page, page: Page;
        beforeEach(async () => {
            popup = await browser.page("popup.html");
            page = await browser.page(LETTER);
        });
        const stay = async () => {
            await press(popup, "Stay on this");
            await press(popup, "Until I say");
            await says(popup, "Eleven sites wait until you let them through.");
        };

        it("a site waits, and going back leads to where they were", async () => {
            await stay();
            await page.click("#on");
            await arrives(page, /away\.html/);
            await says(page, "YouTube can wait. You asked Cortex to say so.");
            expect(await textOf(page)).toContain(GOAL);
            await press(page, "Go back");
            await arrives(page, LETTER);
        });

        it("our page follows a new goal at once", async () => {
            await stay();
            await page.click("#on");
            await arrives(page, /away\.html/);
            await press(popup, GOAL);
            await popup.getByRole("textbox").fill("write chapter two");
            await popup.keyboard.press("Enter");
            await says(page, "write chapter two");
        });

        it("the browser's own Back is no trap", async () => {
            await stay();
            await page.click("#on");
            await arrives(page, /away\.html/);
            await back(page).catch(() => undefined);
            await arrives(page, LETTER);
        });

        it("they get through when they insist, and going back takes one step", async () => {
            await stay();
            await page.click("#on");
            await arrives(page, /away\.html/);
            await press(page, "Open it anyway");
            await arrives(page, LECTURE);
            await says(popup, "Ten sites wait until you let them through.");
            await back(page);
            expect(page.url()).toBe(LETTER);
            await page.click("#on");
            await arrives(page, LECTURE);
        });

        it("a site can always be let through, and be made to wait again where its name stands", async () => {
            await stay();
            await page.click("#on");
            await arrives(page, /away\.html/);
            await press(page, "Always let this site through");
            await arrives(page, LECTURE);
            await press(popup, "Ten sites wait until you let them through.");
            await press(popup, /^YouTube/);
            await says(popup, "Eleven sites wait until you let them through.");
            await press(popup, "Done");
            const fresh = await browser.context.newPage();
            await fresh.goto(ANOTHER).catch(() => undefined);
            await arrives(fresh, /away\.html/);
        });

        it("a site that they name themselves waits like the others, by its address", async () => {
            await stay();
            await press(popup, "Eleven sites wait until you let them through.");
            await popup.getByRole("textbox", { name: "Another site" }).fill(ESSAY);
            await popup.keyboard.press("Enter");
            await says(popup, "Twelve sites wait until you let them through.");
            const tab = await browser.context.newPage(), site = new URL(ESSAY).hostname;
            await tab.goto(ESSAY).catch(() => undefined);
            await arrives(tab, /away\.html/);
            await says(tab, `${site} can wait. You asked Cortex to say so.`);
            await press(tab, "Always let this site through");
            await arrives(tab, ESSAY);
            await says(popup, "Eleven sites wait until you let them through.");
        });

        it("nobody loses a page they were on, or one they return to", async () => {
            const before = await browser.page(LECTURE);
            await before.goto(ESSAY);
            await stay();
            // A slip on the trackpad, and back again.
            await back(before);
            expect(before.url()).toBe(LECTURE);
            await before.goto(ANOTHER);
            await before.waitForTimeout(500);
            expect(before.url()).toBe(ANOTHER);
            await back(before);
            await before.goForward({ waitUntil: "commit" });
            await before.waitForTimeout(500);
            expect(before.url()).toBe(ANOTHER);
            // From the page they are on they may go on in a new tab as well.
            const [next] = await Promise.all([browser.context.waitForEvent("page"), before.click("#new")]);
            await next.waitForTimeout(500);
            expect(next.url()).toBe(LECTURE);
        });

        it("a tab that was opened for the site is closed when they turn back", async () => {
            await stay();
            const [fresh] = await Promise.all([browser.context.waitForEvent("page"), page.click("#new")]);
            await arrives(fresh, /away\.html/);
            const closed = fresh.waitForEvent("close");
            await press(fresh, "Go back");
            await closed;
            expect(page.isClosed()).toBe(false);
        });

        it("both of two pages they agreed to are opened, on whatever site and however slow it is", async () => {
            for (const address of [LECTURE, ANOTHER]) web.has(address, { after: 700 });
            await stay();
            for (const [index, target] of [LECTURE, ANOTHER].entries()) {
                cortex.target = target;
                cortex.suggest("proposed", { id: `int_${index}` });
                await pressMain(popup, cortex, "proposed");
                await cortex.until("INTERVENTION_RECEIPT", index + 1);
            }
            await expect.poll(() => browser.urls(), { timeout: 10_000 }).toEqual(expect.arrayContaining([LECTURE, ANOTHER]));
            await page.waitForTimeout(1_000);
            expect((await browser.urls()).filter((url) => url.includes("away.html"))).toEqual([]);
            for (const address of [LECTURE, ANOTHER]) web.has(address, {});
        });

        it("what stands on Cortex's own list opens, also when the worker sleeps", async () => {
            cortex.change = { pick_up: [{ id: "talk", title: "A talk", detail: "29 min left", href: ANOTHER }] };
            cortex.sendDay();
            await stay();
            const tab = await browser.page("newtab.html");
            await tab.getByRole("link", { name: /A talk/ }).waitFor();
            await browser.sleep();
            await press(tab, /A talk/, "link");
            await arrives(tab, ANOTHER);
            await tab.waitForTimeout(700);
            expect(tab.url()).toBe(ANOTHER);
        });

        it("it is over when they let go, and our page stays and offers the way on", async () => {
            await stay();
            await page.click("#on");
            await arrives(page, /away\.html/);
            await press(popup, "Let them through");
            await says(popup, dayNamed("two Macs").detail ?? "");
            await says(page, "YouTube is open again.");
            await page.waitForTimeout(500);
            expect(page.url()).toContain("away.html");
            await press(page, "Go on to YouTube");
            await arrives(page, LECTURE);
            const fresh = await browser.page(ANOTHER);
            await fresh.waitForTimeout(500);
            expect(fresh.url()).toBe(ANOTHER);
        });

        it("our page stays when Cortex is paused from somewhere else, and says so", async () => {
            await stay();
            await page.click("#on");
            await arrives(page, /away\.html/);
            const before = web.asked.filter((address) => address === LECTURE).length;
            cortex.sendDay("paused");
            await says(page, "Paused until 16:32.");
            await page.waitForTimeout(500);
            expect(web.asked.filter((address) => address === LECTURE)).toHaveLength(before);
            cortex.sendDay("two Macs");
            await says(page, "YouTube can wait. You asked Cortex to say so.");
        });

        it("it holds without Cortex, and can be let go of there", async () => {
            await stay();
            await cortex.stop();
            await says(popup, "Cortex isn’t running on this Mac.");
            expect(await buttonsOn(popup)).toEqual(["Eleven sites wait until you let them through.", "Start Cortex", "Let them through"]);
            await page.click("#on");
            await arrives(page, /away\.html/);
            expect(await textOf(page)).toContain(GOAL);
            await press(popup, "Let them through");
            await says(page, "YouTube is open again.");
        });

        it("whoever quits Cortex lets go of it as well", async () => {
            await stay();
            await press(popup, "Pause");
            await press(popup, "Until I say");
            await press(popup, "Quit Cortex");
            await says(popup, "Cortex isn’t running on this Mac.");
            expect(await buttonsOn(popup)).toEqual(["Start Cortex"]);
            await page.click("#on");
            await page.waitForTimeout(700);
            expect(page.url()).toBe(LECTURE);
        });
    });

    it("tells how the day was, and sets where tomorrow begins, on every page at once", async () => {
        const { told = [], begin } = dayNamed("day ended"), { begin: set } = dayNamed("tomorrow is set");
        const popup = await browser.page("popup.html"), tab = await browser.page("newtab.html");
        cortex.sendDay("day ended");
        for (const page of [popup, tab]) for (const fact of told) await says(page, fact);
        await press(tab, `${begin?.title} ${begin?.detail}`);
        expect((await cortex.until("PICK_UP_ACT")).payload).toEqual({ ids: [begin?.id], tomorrow: true, request_id: expect.stringMatching(/^[0-9a-f]{32}$/) });
        cortex.sendDay("tomorrow is set");
        for (const page of [popup, tab]) await says(page, set?.note ?? "");
        expect(cortex.said("PICK_UP_ACT")).toHaveLength(1);
    });

    it("shows a day that others may see like any other, and keeps the suggestion from them", async () => {
        const { title, detail } = dayNamed("screen shared"), popup = await browser.page("popup.html"), tab = await browser.page("newtab.html");
        cortex.suggest("proposed");
        await says(popup, cortex.suggestion?.title ?? "");
        cortex.sendDay("screen shared");
        for (const page of [popup, tab]) {
            await says(page, title);
            await says(page, detail ?? "");
            expect(await textOf(page)).not.toMatch(/parser|MacBook|Mac Studio/);
        }
        expect((await browser.snapshot())?.suggestion).toBeNull();
        cortex.sendDay("two Macs");
        await says(popup, cortex.suggestion?.title ?? "");
        await says(tab, GOAL);
    });

    it("says which page is in front as soon as it is another one, and nothing during a pause", async () => {
        type Word = { readonly tab?: { readonly title: string; readonly url: string; readonly page: string; readonly is_active: boolean } };
        const words = () => cortex.said("IN_FRONT").map(({ payload }) => payload as Word);
        const front = (title: string) => expect.poll(() => words().at(-1)?.tab?.title, { timeout: 10_000 }).toBe(title);
        const signed = `${LETTER}?token=abc`;
        web.has(signed, { title: "A letter" });
        web.has(ESSAY, {
            title: "An essay", body: `<button onclick="history.pushState({}, '', '/two'); setTimeout(() => { document.title = 'Its second part'; }, 1500)">on</button>
                <a href="#notes">notes</a><button onclick="document.title += '!'">count</button>`,
        });
        const letter = await browser.page(signed);
        await front("A letter");
        const essay = await browser.page(ESSAY);
        await front("An essay");
        expect(words().at(-1)?.tab).toMatchObject({ url: "https://essay.test", is_active: true });
        // It goes on without loading, and finds its title later.
        const { page: before } = words().at(-1)?.tab ?? {};
        await press(essay, "on");
        await front("Its second part");
        expect(words().at(-1)?.tab?.page).not.toBe(before);
        await letter.bringToFront();
        await front("A letter");
        expect(JSON.stringify(words())).not.toContain("token=abc");

        cortex.sendDay("paused");
        await browser.finds("up");
        await letter.waitForTimeout(1_200);
        const { length } = words();
        await essay.bringToFront();
        await essay.waitForTimeout(1_500);
        expect(words()).toHaveLength(length);
        cortex.sendDay("two Macs");
        await front("Its second part");
        // It said the last word when that was so, and none in between.
        expect(words()).toHaveLength(length + 1);
        web.has(signed, {});
        web.has(ESSAY, {});
    });

    it("tells Cortex what is open, but not what it says or where exactly it is", async () => {
        web.has("https://untitled.test/?token=abc", { title: "" });
        await browser.page(`${LETTER}?token=abc`);
        // Chrome shows a page without a title under its whole address.
        await browser.page("https://untitled.test/?token=abc");
        cortex.say("CONTEXT_REQUEST", {}, { correlation_id: "question-1" });
        const answer = await cortex.until("CONTEXT_RESPONSE");
        expect(answer.correlation_id).toBe("question-1");
        expect(JSON.stringify(answer.payload)).not.toContain("token=abc");
        expect(answer.payload).toMatchObject({ browser_context: { active_tab_url: "https://untitled.test", active_tab_title: "untitled.test" } });
    });

    it("names the page somebody is reading first, and what was opened behind it last", async () => {
        web.has("https://paper.test/", { title: "The paper", body: Array.from({ length: 6 }, (_, link) => `<a id="link-${link}" target="_blank" href="https://later.test/${link}">${link}</a>`).join(" ") });
        const paper = await browser.page("https://paper.test/");
        for (let link = 0; link < 6; link += 1) await paper.click(`#link-${link}`, { modifiers: ["Meta"] });
        await expect.poll(async () => (await browser.tabs()).length, { timeout: 10_000 }).toBeGreaterThanOrEqual(7);
        await paper.waitForTimeout(300);
        cortex.say("WORKSPACE_REPORT", {}, { correlation_id: "question-1" });
        const { payload } = await cortex.until("WORKSPACE_REPORT");
        const pages = payload.pages as { title: string }[];
        expect([pages.length, pages[0]?.title]).toEqual([5, "The paper"]);
    });

    it("gives way to the browser's own new tab for whoever wants that, and touches no other tab", async () => {
        const letter = await browser.page(LETTER);
        cortex.say("SETTINGS_SYNC", { execution_mode: "authorized", minimum_consent_revision: 0, new_tab_page: false });
        await expect.poll(() => browser.kept("new_tab"), { timeout: 10_000 }).toBe(false);
        await browser.page("newtab.html").catch(() => undefined);
        // Playwright loses sight of the browser's own pages, so the browser is asked.
        await expect.poll(() => browser.urls(), { timeout: 10_000 }).toContain("chrome://new-tab-page/");
        expect([await browser.urls(), letter.url()]).toEqual([expect.arrayContaining([LETTER]), LETTER]);
    });

    it("erases everything about the person when they have it erased in Cortex", async () => {
        const popup = await browser.page("popup.html");
        await press(popup, "Stay on this");
        await press(popup, "Until I say");
        cortex.suggest("proposed");
        await pressMain(popup, cortex, "proposed");
        await cortex.until("INTERVENTION_RECEIPT");
        const kept = async () => JSON.stringify(await browser.worker("Promise.all([chrome.storage.local.get(null), chrome.storage.session.get(null)])"));
        await expect.poll(kept, { timeout: 10_000 }).toMatch(/parser/);

        // They have gone to the window of Cortex for it. A suggestion would not go from under their pointer.
        await popup.mouse.move(1, 1);
        // By then Cortex has erased what it had itself, and knows of no day.
        cortex.suggestion = null;
        cortex.day = "nothing yet";
        cortex.say("FORGET_EVERYTHING", {}, { correlation_id: "ask_1" });
        expect(await cortex.until("FORGET_EVERYTHING")).toMatchObject({ correlation_id: "ask_1", payload: { forgotten: true } });
        await says(popup, dayNamed("nothing yet").detail ?? "");
        expect(await kept()).not.toMatch(/parser/);
        expect(await buttonsOn(popup)).toEqual(["Open Cortex", QUESTION, "Pause"]);
    });

    it("notices when Cortex goes, and is there when it comes back", async () => {
        const popup = await browser.page("popup.html");
        cortex.suggest("proposed");
        await popup.getByRole("button", { name: cortex.suggestion?.main?.label ?? "", exact: true }).waitFor();
        await cortex.stop();
        await says(popup, "Cortex isn’t running on this Mac.");
        expect(await buttonsOn(popup)).toEqual(["Start Cortex"]);

        // The day so far is still true, and what this browser can open by itself still opens.
        const tab = await browser.page("newtab.html");
        expect(await textOf(tab)).toContain(GOAL);
        expect(await textOf(tab)).toContain("Cortex isn’t running on this Mac.");
        expect(await textOf(tab)).not.toContain(FILE);
        expect(await tab.getByRole("link").count()).toBe(2);

        await press(tab, "Start Cortex");
        await cortex.until("IDENTIFY", 2);
        await tab.getByRole("button", { name: "Pause" }).waitFor();
        expect(browser.asked).toContain("launch");
    });

    it("ends Cortex and says so only when somebody has seen it", async () => {
        const popup = await browser.page("popup.html");
        await press(popup, "Pause");
        await press(popup, "Until I say");
        await press(popup, "Quit Cortex");
        await says(popup, "Cortex isn’t running on this Mac.");
        expect(browser.asked.at(-1)).toBe("stop");
        expect(cortex.running).toBe(false);
    });

    it("asks for the key anew when Cortex has another one", async () => {
        await cortex.stop();
        cortex.key = "f".repeat(64);
        await cortex.start();
        const popup = await browser.page("popup.html");
        await cortex.until("IDENTIFY", 2);
        await says(popup, GOAL);
        expect(browser.asked.filter((command) => command === "get_key")).toHaveLength(2);
    });
});

describe("without Cortex", () => {
    let cortex: Cortex, browser: Browser;
    beforeEach(() => { cortex = new Cortex(); });
    afterEach(async () => { await browser.close(); await cortex.stop(); });

    it("opens the setup page once, which goes on by itself when Cortex is there", async () => {
        browser = await Browser.open({ cortex, web });
        const setup = await browser.setup();
        await says(setup, "Now open Cortex.");
        await press(setup, "Open Cortex");
        await says(setup, "This is your day.");
        expect(browser.asked).toContain("launch");
        // There is something to do next, and it leads to the day.
        const [tab] = await Promise.all([browser.context.waitForEvent("page"), press(setup, "Open a new tab")]);
        await arrives(tab, /newtab\.html/);
        await says(tab, GOAL);
    });

    it("says what is wrong when it cannot be started", async () => {
        browser = await Browser.open({ cortex, web });
        browser.launches = false;
        const popup = await browser.page("popup.html");
        await press(popup, "Start Cortex");
        await says(popup, "Cortex didn’t start.");
        expect(await buttonsOn(popup)).toEqual(["Try again"]);
    });

    it("does not offer to start an app it has never met", async () => {
        browser = await Browser.open({ cortex, web, linked: false });
        const popup = await browser.page("popup.html");
        await says(popup, "Cortex doesn’t know this browser yet.");
        expect(await buttonsOn(popup)).toEqual(["Show me how"]);
    });

    it("shows an empty sheet, not an error, before the first day", async () => {
        browser = await Browser.open({ cortex, web });
        const tab = await browser.page("newtab.html");
        await says(tab, "Cortex isn’t running on this Mac.");
        expect(await tab.getByRole("img").getAttribute("aria-label")).toBe("No work recorded.");
        expect(tab.url()).toBe(`chrome-extension://${ID}/newtab.html`);
    });
});

describe("when Cortex does not let the browser in", () => {
    let cortex: Cortex, browser: Browser;
    beforeEach(async () => {
        cortex = new Cortex();
        cortex.shut = true;
        await cortex.start();
        browser = await Browser.open({ cortex, web });
        await browser.finds("refused");
    });
    afterEach(async () => { await browser.close(); await cortex.stop(); });

    it("its button brings the window forward, and starts nothing", async () => {
        const popup = await browser.page("popup.html");
        await says(popup, "Cortex didn’t let this browser in.");
        await press(popup, "Open Cortex");
        await expect.poll(() => browser.asked, { timeout: 10_000 }).toContain("raise_dashboard");
        expect(browser.asked).not.toContain("launch");
        await says(popup, "Cortex didn’t let this browser in.");
    });

    it("the setup page goes on by itself once the browser is connected anew", async () => {
        const setup = await browser.setup();
        await says(setup, "connect this browser");
        await setup.waitForTimeout(4_000);
        cortex.shut = false;
        await setup.getByText("This is your day.").waitFor({ timeout: 15_000 });
    });
});

describe("when somebody else has the place of Cortex", () => {
    const ANOTHER_KEY = "e".repeat(64);
    let cortex: Cortex, browser: Browser;
    beforeEach(async () => {
        cortex = new Cortex();
        cortex.knows = ANOTHER_KEY;
        await cortex.start();
        browser = await Browser.open({ cortex, web });
        await browser.finds("down");
    });
    afterEach(async () => { await browser.close(); await cortex.stop(); });

    it("they hear a number and nothing else, and it is as if Cortex did not run", async () => {
        const popup = await browser.page("popup.html");
        await says(popup, "Cortex isn’t running on this Mac.");
        await press(popup, "Start Cortex");
        await expect.poll(() => browser.asked, { timeout: 10_000 }).toContain("launch");
        // What somebody does meanwhile is nobody's business either.
        const page = await browser.page(LETTER);
        await page.waitForTimeout(6_000);
        expect(cortex.said("AUTH").length).toBeGreaterThan(1);
        expect(cortex.heard.map(({ type, payload }) => [type, Object.keys(payload)])).toEqual(cortex.heard.map(() => ["AUTH", ["nonce", "supported_protocol_versions"]]));
        expect(JSON.stringify(cortex.heard)).not.toMatch(new RegExp(`${cortex.key}|letter|browser_`));
        expect(cortex.shown).toEqual([]);
    });

    it("the real one is found once it is there", async () => {
        const popup = await browser.page("popup.html");
        await says(popup, "Cortex isn’t running on this Mac.");
        await cortex.stop();
        cortex.knows = null;
        await cortex.start();
        await popup.getByRole("button", { name: "Pause" }).waitFor({ timeout: 40_000 });
    });
});
