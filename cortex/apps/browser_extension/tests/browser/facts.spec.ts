/**
 * What the other tests believe about Chrome. The first ones are small programs
 * that run twice, in the worker of a real browser and in the one made of memory,
 * and have to come to the same result. The others do the same things to both.
 */
import { cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { RENEWED } from "../../between/build";
import { Browser, BUILT, sleep } from "../support/browser";
import { Chrome } from "../support/chrome";
import { Cortex } from "../support/cortex";
import { Web } from "../support/web";

/** Nothing from outside can be used in here: the text of the function is sent to the browser. */
const FACTS: Readonly<Record<string, () => Promise<unknown>>> = {
    "a tab that is opened behind has a number before it has an address": async () => {
        const before = Date.now();
        const tab = await chrome.tabs.create({ url: "about:blank#mark", active: false });
        let later = tab;
        for (const end = before + 4_000; !later.url && Date.now() < end; later = await chrome.tabs.get(tab.id ?? -1)) {
            await new Promise((resolve) => { setTimeout(resolve, 50); });
        }
        await chrome.tabs.remove(later.id ?? -1);
        const dated = (later.lastAccessed ?? 0) - before;
        return [tab.active, tab.url, tab.pendingUrl, later.url, later.active, dated >= -1 && dated < 5_000];
    },
    "what somebody does to a tab from its menu is known, and does not count as a visit": async () => {
        const { id = -1, lastAccessed } = await chrome.tabs.create({ url: "about:blank#mark", active: false });
        const { pinned, mutedInfo, groupId } = await chrome.tabs.get(id);
        const before = [pinned, mutedInfo?.muted, groupId];
        await chrome.tabs.update(id, { pinned: true, muted: true });
        await new Promise((resolve) => { setTimeout(resolve, 200); });
        const later = await chrome.tabs.get(id);
        await chrome.tabs.remove(id);
        return [before, later.pinned, later.mutedInfo?.muted, later.lastAccessed === lastAccessed];
    },
    "a tab that is gone cannot be asked for, or closed again": async () => {
        const { id = -1 } = await chrome.tabs.create({ url: "about:blank#mark", active: false });
        await chrome.tabs.remove(id);
        const failed = (error: unknown) => /no tab with id/i.test(String(error));
        return Promise.all([chrome.tabs.get(id).catch(failed), chrome.tabs.remove(id).catch(failed), chrome.tabs.update(id, { active: true }).catch(failed)]);
    },
    "of the tabs in a window one is in front": async () => {
        const [from] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
        const { id = -1, windowId } = await chrome.tabs.create({ url: "about:blank#mark", active: false });
        await chrome.tabs.update(id, { active: true });
        const [now] = await chrome.tabs.query({ active: true, windowId });
        await chrome.tabs.update(from?.id ?? -1, { active: true });
        const [again] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
        await chrome.tabs.remove(id);
        return [now?.id === id, again?.id === from?.id];
    },
    "the window used last is told with whether it is in front, and one of its tabs is": async () => {
        const { id: windowId, focused, incognito } = await chrome.windows.getLastFocused();
        const [[tab, ...others], [same]] = await Promise.all([chrome.tabs.query({ active: true, windowId }), chrome.tabs.query({ active: true, lastFocusedWindow: true })]);
        return [focused, incognito, others.length, tab !== undefined && tab.id === same?.id];
    },
    "our own pages are found by where they are, whatever was asked of them": async () => {
        const { id = -1 } = await chrome.tabs.create({ url: chrome.runtime.getURL("away.html?to=1"), active: false });
        await new Promise((resolve) => { setTimeout(resolve, 400); });
        const found = await chrome.tabs.query({ url: `${chrome.runtime.getURL("away.html")}*` });
        await chrome.tabs.remove(id);
        return found.map((tab) => tab.id === id);
    },
    "a tab without a past cannot go back": async () => {
        const { id = -1 } = await chrome.tabs.create({ url: "about:blank#mark", active: false });
        const said = await chrome.tabs.goBack(id).then(() => "went", () => "did not");
        await chrome.tabs.remove(id);
        return said;
    },
    "every arrival is told once, and going back passes over a page nobody has touched": async () => {
        const told: [string, string, string][] = [];
        const at = (page: string) => chrome.runtime.getURL(page);
        const wait = () => new Promise((resolve) => { setTimeout(resolve, 400); });
        const { id = -1 } = await chrome.tabs.create({ url: at("setup.html?one"), active: false });
        await wait();
        chrome.webNavigation.onCommitted.addListener(({ tabId, frameId, url, transitionType: type, transitionQualifiers: how }) => {
            if (tabId === id && frameId === 0) told.push([url.split("?")[1] ?? "", type, how.join(" ")]);
        });
        await chrome.tabs.update(id, { url: at("setup.html?two") });
        await wait();
        await chrome.tabs.update(id, { url: at("setup.html?three") });
        await wait();
        const back = await chrome.tabs.goBack(id).then(() => "went", () => "did not");
        await chrome.tabs.remove(id);
        return [told, back];
    },
    "only what has changed is told, and what was not kept is not there": async () => {
        const told: unknown[] = [];
        chrome.storage.onChanged.addListener((changes, area) => {
            for (const [name, change] of Object.entries(changes)) if (name.startsWith("fact")) told.push([area, name, change.newValue ?? "gone"]);
        });
        await chrome.storage.session.set({ fact1: { a: 1 }, fact2: undefined });
        await chrome.storage.session.set({ fact1: { a: 1 } });
        await chrome.storage.session.set({ fact1: { a: 2 } });
        const kept = await chrome.storage.session.get(["fact1", "fact2", "fact3"]);
        await chrome.storage.session.remove("fact1");
        await chrome.storage.session.remove("fact1");
        await new Promise((resolve) => { setTimeout(resolve, 200); });
        return [told, kept, await chrome.storage.session.get("fact1")];
    },
    "an alarm nobody has set is not there": async () => {
        const before = await chrome.alarms.get("fact") ?? "none";
        await chrome.alarms.create("fact", { periodInMinutes: 5 });
        const { periodInMinutes = 0 } = await chrome.alarms.get("fact") ?? {};
        return [before, periodInMinutes, await chrome.alarms.clear("fact"), await chrome.alarms.clear("fact")];
    },
    "a file of the extension can be read, and one that is not there cannot": async () => {
        const read = (file: string) => fetch(chrome.runtime.getURL(file), { cache: "no-store" }).then(({ ok }) => ok, (error: unknown) => error instanceof TypeError);
        return Promise.all([read("build.json"), read("popup.html"), read("nothing.js")]);
    },
};

let web: Web, cortex: Cortex, browser: Browser;
beforeAll(async () => {
    web = await Web.open();
    cortex = new Cortex();
    browser = await Browser.open({ cortex, web, kept: true });
    await browser.page("newtab.html");
});
afterAll(async () => { await browser.close(); await web.close(); });

describe("in the real browser and in the one made of memory", () => {
    it.each(Object.entries(FACTS))("%s", async (_, fact) => {
        const real = await browser.worker(`(${String(fact)})()`);
        const fake = Chrome.install();
        const { fetch: ordinary } = globalThis;
        globalThis.fetch = fake.fetch as typeof fetch;
        fake.window("https://example.org/");
        try {
            expect(JSON.parse(JSON.stringify(await fact()))).toEqual(real);
        } finally {
            globalThis.fetch = ordinary;
        }
    });
});

/** A small extension that writes down what it hears about tabs, and may do more than ours. */
function listener(): string {
    const folder = mkdtempSync(path.join(tmpdir(), "cortex-listener-"));
    writeFileSync(path.join(folder, "manifest.json"), JSON.stringify({
        manifest_version: 3, name: "Listener", version: "1", permissions: ["tabs", "sessions", "storage", "webNavigation"], background: { service_worker: "background.js" },
    }));
    writeFileSync(path.join(folder, "background.js"), `
        const said = [];
        chrome.runtime.onStartup.addListener(() => { said.push("the browser starts"); });
        chrome.tabs.onCreated.addListener(({ active }) => { said.push("a tab" + (active ? "" : ", behind")); });
        chrome.webNavigation.onCreatedNavigationTarget.addListener(({ url }) => { said.push("a link opens " + url); });
        chrome.webNavigation.onCommitted.addListener(({ frameId, url, transitionType, transitionQualifiers }) => {
            if (frameId === 0 && url.startsWith("https:")) said.push([url, transitionType, ...transitionQualifiers].join(" "));
        });
        globalThis.told = () => said.splice(0);

        const went = [];
        const moved = (what) => ({ frameId, url, transitionQualifiers }) => {
            if (frameId === 0 && url.startsWith("https:")) went.push([what, url, ...(what === "at" ? transitionQualifiers : [])].join(" "));
        };
        chrome.webNavigation.onCommitted.addListener(moved("at"));
        chrome.webNavigation.onHistoryStateUpdated.addListener(moved("renamed"));
        chrome.webNavigation.onCompleted.addListener(moved("loaded"));
        globalThis.moves = () => went.splice(0);

        const seen = [];
        chrome.tabs.onActivated.addListener(() => { seen.push("another tab"); });
        chrome.windows.onFocusChanged.addListener((id) => { seen.push(id === -1 ? "no window" : "another window"); });
        chrome.tabs.onUpdated.addListener((id, { url, title }, { active }) => {
            if (!active || /^about:/.test(url ?? title ?? "")) return;
            if (url) seen.push("at " + url);
            if (title) seen.push("called " + title);
        });
        globalThis.front = () => seen.splice(0);
    `);
    return folder;
}

/** Nothing from outside can be used in here either. No page of an extension may be open before: see `kept` in `support/browser.ts`. */
const VISIT = async () => {
    const wait = () => new Promise((resolve) => { setTimeout(resolve, 300); });
    const [from] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
    const told: unknown[] = [];
    chrome.tabs.onCreated.addListener(({ lastAccessed }) => { told.push(lastAccessed); });
    const { id = -1, lastAccessed: made } = await chrome.tabs.create({ url: "about:blank#mark", active: false });
    const moments: unknown[] = [];
    const look = async () => { moments.push((await chrome.tabs.get(id)).lastAccessed); };
    await chrome.tabs.update(id, { url: "https://visit.test/" });
    await wait();
    await look();
    await chrome.tabs.update(id, { active: true });
    await wait();
    await look();
    await chrome.tabs.update(from?.id ?? -1, { active: true });
    await wait();
    await look();
    await chrome.tabs.remove(id);
    const [before, there, after] = moments;
    return [typeof made, told[0] === made, before === made, Number(there) > Number(made), after === there];
};

describe("what Chrome says about where tabs go", () => {
    const LETTER = "https://letter.test/", LECTURE = "https://www.youtube.com/watch?v=1";
    let folder: string, real: Browser;
    beforeAll(async () => {
        folder = listener();
        real = await Browser.open({ cortex, web, extension: folder, kept: true });
    });
    afterAll(async () => { await real.close(); rmSync(folder, { recursive: true, force: true }); });

    /** What the real one has said since the last time: so many things, or more. */
    const heard = async (count: number): Promise<readonly string[]> => {
        const said: string[] = [];
        for (let tries = 0; tries < 100 && said.length < count; tries += 1) {
            await sleep(50);
            said.push(...await real.worker("told()") as string[]);
        }
        await sleep(300);
        return [...said, ...await real.worker("told()") as string[]];
    };
    /** The same from the one made of memory. */
    const tells = (chrome: Chrome) => {
        const told: string[] = [];
        chrome.created.addListener(({ active }) => { told.push(`a tab${active ? "" : ", behind"}`); });
        chrome.led.addListener(({ url }) => { told.push(`a link opens ${url}`); });
        chrome.committed.addListener(({ url, transitionType, transitionQualifiers }) => { if (url.startsWith("https:")) told.push([url, transitionType, ...transitionQualifiers].join(" ")); });
        return () => told.splice(0);
    };

    it("is the same in the one made of memory, whatever a person does", async () => {
        const chrome = Chrome.install();
        const says = tells(chrome);
        const both = async () => {
            const expected = says();
            expect(await heard(expected.length)).toEqual(expected);
        };
        const page = await real.page(LETTER);
        chrome.window("about:blank");
        says();
        const here = chrome.open(LETTER);
        await both();

        await page.click("#on");
        chrome.go(here, LECTURE);
        await both();

        await page.goBack({ waitUntil: "commit" });
        chrome.turn(here, -1);
        await both();

        await page.reload();
        chrome.reload(here);
        await both();

        await page.click("#new");
        const fresh = chrome.open(LECTURE, { from: here });
        await both();

        await page.click("#new", { modifiers: ["Meta"] });
        chrome.open(LECTURE, { from: here, active: false });
        await both();

        await real.worker(`chrome.tabs.query({ active: true }).then(([tab]) => chrome.tabs.duplicate(tab.id))`);
        chrome.duplicate(fresh);
        await both();

        await real.worker(`chrome.tabs.query({ active: true }).then(([tab]) => chrome.tabs.remove(tab.id)).then(() => new Promise((resolve) => setTimeout(resolve, 300))).then(() => chrome.sessions.restore())`);
        chrome.close(chrome.tabs.at(-1) ?? here);
        chrome.reopen();
        await both();
    });

    it("dates a tab that is opened behind by its creation, wherever it goes, until somebody is there, and then by that moment", async () => {
        const said = await real.worker(`(${String(VISIT)})()`);
        const chrome = Chrome.install();
        chrome.window("about:blank");
        expect(said).toEqual(["number", true, true, true, true]);
        expect(await VISIT()).toEqual(said);
        await real.worker("told()");
    });

    it("is the same as well when a page or its site does something to the address", async () => {
        const FROM = "https://moves.test/from", TO = "https://moves.test/to", LOADED = "https://moves.test/loaded", CLICK = "https://moves.test/click";
        web.has(FROM, { sendsTo: TO });
        web.has(LOADED, { body: `<script>location.replace("${TO}");</script>` });
        web.has(CLICK, { body: `<script>history.replaceState(null, "", "?early");</script><a href="#there">there</a><button onclick="history.pushState(null, '', '?late')">late</button>` });
        const chrome = Chrome.install(), moves: string[] = [];
        chrome.forwards.set(FROM, TO);
        chrome.committed.addListener(({ url, transitionQualifiers }) => { moves.push(["at", url, ...transitionQualifiers].join(" ")); });
        chrome.renamed.addListener(({ url }) => { moves.push(`renamed ${url}`); });
        chrome.completed.addListener(({ url }) => { moves.push(`loaded ${url}`); });
        const tab = chrome.window("about:blank");
        const page = await real.page("about:blank");
        const both = async () => {
            await sleep(500);
            const said = await real.worker("moves()");
            expect(said).toEqual(moves.splice(0));
        };
        await real.worker("moves()");
        moves.length = 0;

        await page.goto(FROM);
        chrome.go(tab, FROM);
        await both();

        await page.goto(LOADED).catch(() => undefined);
        chrome.heavy = true;
        chrome.go(tab, LOADED);
        chrome.heavy = false;
        chrome.sends(tab, TO);
        await both();

        await page.goto(CLICK);
        chrome.heavy = true;
        chrome.go(tab, CLICK);
        chrome.slides(tab, `${CLICK}?early`);
        chrome.loads(tab);
        await both();

        // Another place on the same page is no other page.
        await page.click("a");
        await both();
        await page.click("button");
        chrome.slides(tab, `${CLICK}?late`);
        await both();
    });

    it("a browser that starts with its pages loads them anew, and gives them numbers that it has never given before", async () => {
        const before = (await real.tabs()).map(({ id }) => id);
        await real.quit();
        await real.start();
        expect(Math.min(...(await real.tabs()).map(({ id }) => id))).toBeGreaterThan(Math.max(...before));
        const said = await heard(2);
        expect(said).toContain("the browser starts");
        const arrivals = said.filter((line) => line.startsWith("https:"));
        expect(arrivals.length).toBeGreaterThan(0);
        for (const line of arrivals) expect(line).toMatch(/ reload$/);
    });

    it("says of the tab in front what the one made of memory says", async () => {
        const NEXT = "https://www.youtube.com/watch?v=2";
        web.has(LECTURE, {
            title: "Lecture 1",
            body: `<button onclick="history.pushState({}, '', '/watch?v=2'); setTimeout(() => { document.title = 'Lecture 2'; }, 300)">next</button><a id="new" target="_blank" href="${LETTER}">new</a>`,
        });
        const chrome = Chrome.install(), seen: string[] = [];
        chrome.activated.addListener(() => { seen.push("another tab"); });
        chrome.focus.addListener((id) => { seen.push(id === -1 ? "no window" : "another window"); });
        chrome.updated.addListener((_, { url, title }, { active }) => {
            if (active && url) seen.push(`at ${url}`);
            if (active && title) seen.push(`called ${title}`);
        });
        const both = async () => {
            await sleep(700);
            const [real_, memory] = [await real.worker("front()") as string[], seen.splice(0)];
            // They come at the same moment, and in no order that anybody could rely on.
            expect(real_.sort()).toEqual(memory.sort());
            return memory;
        };
        const page = await real.page(LETTER);
        chrome.window("about:blank");
        const here = chrome.open(LETTER);
        await sleep(700);
        await real.worker("front()");
        seen.length = 0;

        await page.goto(LECTURE);
        chrome.go(here, LECTURE);
        chrome.names(here, "Lecture 1");
        expect(await both()).toEqual([`at ${LECTURE}`, "called Lecture 1"]);

        // The address is another one long before the title is.
        await page.getByRole("button", { name: "next" }).click();
        chrome.slides(here, NEXT);
        expect([here.title, await page.title()]).toEqual(["Lecture 1", "Lecture 1"]);
        chrome.names(here, "Lecture 2");
        expect(await both()).toEqual([`at ${NEXT}`, "called Lecture 2"]);

        await page.goto(LECTURE);
        chrome.go(here, LECTURE);
        chrome.names(here, "Lecture 1");
        await both();
        await page.click("#new", { modifiers: ["Meta"] });
        const behind = chrome.open(LETTER, { from: here, active: false });
        chrome.names(behind, LETTER);
        expect(await both()).toEqual([]);

        await real.worker("chrome.tabs.query({ currentWindow: true }).then((tabs) => chrome.tabs.update(tabs.at(-1).id, { active: true }))");
        chrome.look(behind);
        expect(await both()).toEqual(["another tab"]);

        await real.worker(`chrome.windows.create({ url: "${LETTER}" })`);
        chrome.names(chrome.window(LETTER), LETTER);
        expect(await both()).toEqual(["another tab", "another window", `at ${LETTER}`, `called ${LETTER}`]);
    });
});

describe("a page into which somebody has typed something", () => {
    const FORM = "https://form.test/";
    beforeAll(() => { web.has(FORM, { title: "A form", body: `<textarea></textarea><script>addEventListener("beforeunload", (event) => event.preventDefault());</script>` }); });

    /** Told to close it, once or twice, and what one sees then. */
    const PROGRAM = `(async () => {
        const [tab] = await chrome.tabs.query({ url: "${FORM}*" });
        const wait = (ms) => new Promise((resolve) => { setTimeout(resolve, ms, "nothing yet"); });
        const front = async () => (await chrome.tabs.get(tab.id).catch(() => ({ active: "gone" }))).active;
        const before = await front();
        const first = await Promise.race([chrome.tabs.remove(tab.id).then(() => "closed"), wait(1500)]);
        const between = await front();
        await Promise.race([chrome.tabs.remove(tab.id), wait(1500)]);
        return [before, first, between, await front()];
    })()`;

    it("comes to the front and asks, and closing it once more does so without the answer", async () => {
        const page = await browser.page(FORM);
        await page.click("textarea");
        await page.keyboard.type("a letter");
        await browser.page("newtab.html");
        // Whoever looks at its pages answers such questions, and always with no.
        await browser.leave();
        const real = await browser.worker(PROGRAM);
        await browser.watch();

        const fake = Chrome.install();
        fake.window("https://example.org/");
        const form = fake.open(FORM);
        fake.types(form);
        fake.open("https://example.org/other");
        const memory = await (0, eval)(PROGRAM) as unknown;
        expect(real).toEqual([false, "nothing yet", true, "gone"]);
        expect(memory).toEqual(real);
    });
});

it("Chrome closes our pages when it loads the extension anew, but not its own new tab", async () => {
    const copy = mkdtempSync(path.join(tmpdir(), "cortex-copy-"));
    cpSync(BUILT, copy, { recursive: true });
    const real = await Browser.open({ cortex, web, extension: copy });
    try {
        await real.page("away.html?to=1");
        await real.worker(`chrome.tabs.create({ url: "chrome://newtab/" })`);
        await sleep(300);
        // It looks for an update by itself now and then, and if it did so just now it would load itself anew in the middle of this. A mark that it has gone by once it leaves alone.
        await real.worker(`chrome.storage.local.set({ ${RENEWED}: "another" })`);
        // Its files are read from the folder, not from what the browser has loaded.
        const file = path.join(copy, "build.json"), mark = readFileSync(file, "utf8");
        writeFileSync(file, mark.replace(/"build":"\w+"/, '"build":"another"'));
        expect(await real.worker(`fetch(chrome.runtime.getURL("build.json")).then((found) => found.json()).then(({ build }) => build)`)).toBe("another");
        // With another mark beside it, it would load itself anew a second time in the middle of this.
        writeFileSync(file, mark);
        await real.loadsAnew();
        await sleep(1_000);
        const urls = await real.urls();
        expect([urls.filter((url) => url.startsWith("chrome-extension:")), urls.filter((url) => url === "chrome://newtab/").length]).toEqual([[], 1]);
    } finally {
        await real.close();
        rmSync(copy, { recursive: true, force: true });
    }
});
