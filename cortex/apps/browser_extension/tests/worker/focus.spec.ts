/** "Stay on this": what a tab shows after it went to a distracting site, through the whole worker. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { meant, NAMES, siteOf } from "../../worker/focus/sites";
import { ID, type Tab } from "../support/chrome";
import { toDo } from "../support/commands";
import { dayNamed } from "../support/documents";
import { EPOCH, Extension } from "../support/extension";

const LETTER = "https://example.org/letter";
const LECTURE = "https://www.youtube.com/watch?v=1", ANOTHER = "https://www.youtube.com/watch?v=2";
const away = (address: string) => `chrome-extension://${ID}/away.html?to=${encodeURIComponent(address)}`;
const MINUTE = 60_000;

afterEach(() => { vi.useRealTimers(); });

/** Somebody stays, and has one tab with a letter in it. */
async function staying(minutes = 0, first = LETTER): Promise<{ readonly extension: Extension; readonly tab: Tab }> {
    const extension = new Extension();
    const tab = extension.chrome.window(first);
    await extension.wakes();
    await extension.meets();
    await extension.press({ type: "stay", minutes });
    return { extension, tab };
}

const shows = (tab: Tab) => tab.pages[tab.at];
async function turns(extension: Extension, tab: Tab, by = -1): Promise<string | undefined> {
    extension.chrome.turn(tab, by);
    await extension.settles();
    return shows(tab);
}
async function opens(extension: Extension, url: string, how: Parameters<Extension["chrome"]["open"]>[1] = {}): Promise<Tab> {
    const tab = extension.chrome.open(url, how);
    await extension.settles();
    return tab;
}

describe("a site that waits", () => {
    it("gives way to our page when a tab arrives there from somewhere else", async () => {
        const { extension, tab } = await staying();
        expect(await extension.goes(tab, LECTURE)).toBe(away(LECTURE));
        // Two steps back, over the site, are where they were.
        expect(await turns(extension, tab, -2)).toBe(LETTER);
    });

    it("does not wait if nobody wants to stay on anything", async () => {
        const extension = await Extension.up();
        expect(shows(await opens(extension, LECTURE))).toBe(LECTURE);
    });

    it("waits without Cortex as well", async () => {
        const { extension, tab } = await staying();
        await extension.hangsUp();
        expect(await extension.goes(tab, LECTURE)).toBe(away(LECTURE));
    });

    it("waits no longer once somebody quits Cortex, whether or not that works", async () => {
        const { extension, tab } = await staying();
        await extension.press({ type: "stop" });
        expect((await extension.shown()).stay).toBeNull();
        expect(await extension.goes(tab, LECTURE)).toBe(LECTURE);
    });

    it("does not wait while Cortex is paused, and is not taken away afterwards", async () => {
        const { extension, tab } = await staying();
        await extension.says("DAY_VIEW", { ...dayNamed("paused"), rev: 1e6 });
        expect((await extension.shown()).stay).toBeNull();
        expect(await extension.goes(tab, LECTURE)).toBe(LECTURE);
        await extension.says("DAY_VIEW", { ...dayNamed("two Macs"), rev: 1e6 + 1 });
        expect((await extension.shown()).stay).not.toBeNull();
        expect(await extension.goes(tab, ANOTHER)).toBe(ANOTHER);
        expect(shows(await opens(extension, LECTURE))).toBe(away(LECTURE));
    });

    it("does not mind what other pages have inside", async () => {
        const { extension, tab } = await staying();
        extension.chrome.frame(tab, "https://www.youtube.com/embed/1");
        await extension.settles();
        expect(shows(tab)).toBe(LETTER);
    });

    it("waits again in a tab that had left it", async () => {
        const { extension, tab } = await staying(0, LECTURE);
        await extension.goes(tab, LETTER);
        expect(await extension.goes(tab, LECTURE)).toBe(away(LECTURE));
    });

    it("waits in private windows as little as anybody writes them down", async () => {
        const { extension } = await staying();
        extension.chrome.window(LECTURE, { incognito: true });
        const secret = await opens(extension, "https://www.reddit.com/");
        await extension.press({ type: "stay", minutes: 0 });
        expect(shows(secret)).toBe("https://www.reddit.com/");
        const { staying: kept } = await extension.chrome.local.get("staying");
        expect(kept).toEqual({ since: Date.now(), ends: null, opened: [], there: {}, held: {} });
    });
});

describe("a page somebody is on", () => {
    it("is never replaced", async () => {
        const { extension, tab } = await staying(0, LECTURE);
        expect(await extension.goes(tab, ANOTHER)).toBe(ANOTHER);
    });

    it("leads on to the next one in a new tab as well, but not from elsewhere", async () => {
        const { extension, tab } = await staying(0, LECTURE);
        expect(shows(await opens(extension, ANOTHER, { from: tab, active: false }))).toBe(ANOTHER);
        // Whoever writes an address into a new tab is on nothing there yet.
        expect(shows(await opens(extension, ANOTHER))).toBe(away(ANOTHER));
        const letter = await opens(extension, LETTER);
        expect(shows(await opens(extension, ANOTHER, { from: letter }))).toBe(away(ANOTHER));
        expect(shows(await opens(extension, "https://www.reddit.com/", { from: tab }))).toBe(away("https://www.reddit.com/"));
    });

    it("is not replaced when they return to it either", async () => {
        const extension = new Extension();
        const tab = extension.chrome.window(LECTURE);
        extension.chrome.go(tab, LETTER);
        await extension.wakes();
        await extension.meets();
        await extension.press({ type: "stay", minutes: 0 });
        expect(await turns(extension, tab)).toBe(LECTURE);
        // What lies ahead is still there.
        expect(await turns(extension, tab, 1)).toBe(LETTER);
    });

    it("is still theirs when they close it by mistake and open it again, copy it, or load it anew", async () => {
        const { extension, tab } = await staying(0, LECTURE), { chrome } = extension;
        const copy = chrome.duplicate(tab);
        await extension.settles();
        expect(shows(copy)).toBe(LECTURE);
        chrome.close(copy);
        const again = chrome.reopen();
        await extension.settles();
        expect(shows(again)).toBe(LECTURE);
        chrome.reload(again);
        await extension.settles();
        expect(shows(again)).toBe(LECTURE);
        expect(await extension.goes(again, ANOTHER)).toBe(ANOTHER);
    });

    it("is still theirs after the worker has slept", async () => {
        const { extension, tab } = await staying(0, LECTURE);
        await extension.sleeps();
        expect(await extension.goes(tab, ANOTHER)).toBe(ANOTHER);
    });

    it("is still theirs after the browser was started anew, whatever number its tab had", async () => {
        const { extension } = await staying(0, LECTURE), { chrome } = extension;
        await extension.goes(chrome.open(LETTER), LECTURE);
        await extension.restarts();
        expect(chrome.urls()).toEqual([LECTURE, away(LECTURE)]);
        const [on, held] = chrome.tabs;
        if (on) expect(await extension.goes(on, ANOTHER)).toBe(ANOTHER);
        // Our page was brought back too, and it is still no way around it.
        if (held) expect(await extension.goes(held, ANOTHER)).toBe(away(LECTURE));
        expect(shows(await opens(extension, LECTURE))).toBe(away(LECTURE));
    });

    it("is still theirs if the browser brought it back before anybody listened", async () => {
        const { extension } = await staying(0, LECTURE);
        await extension.restarts(false);
        const [on] = extension.chrome.tabs;
        if (on) expect(await extension.goes(on, ANOTHER)).toBe(ANOTHER);
    });
});

describe("our page", () => {
    async function held() {
        const all = await staying();
        await all.extension.goes(all.tab, LECTURE);
        return all;
    }

    it("is no trap: the browser's own Back leads to where they were", async () => {
        const { extension, tab } = await held();
        extension.chrome.back(tab);
        await extension.settles();
        expect(shows(tab)).toBe(LETTER);
    });

    it("is no trap either if that leads over the site, also after the worker has slept", async () => {
        const { extension, tab } = await held();
        await extension.sleeps();
        expect(await turns(extension, tab)).toBe(LETTER);
    });

    it("stays when they ask for the same site once more", async () => {
        const { extension, tab } = await held();
        expect(await extension.goes(tab, "https://www.youtube.com/feed")).toBe(away(LECTURE));
    });

    it("stands in for another site as well", async () => {
        const { extension, tab } = await held();
        expect(await extension.goes(tab, "https://www.reddit.com/")).toBe(away("https://www.reddit.com/"));
    });

    it("is no trap and no way around it either if it is still there from an earlier time", async () => {
        const { extension, tab } = await staying(25);
        await extension.goes(tab, LECTURE);
        await extension.passes(26 * MINUTE);
        await extension.press({ type: "stay", minutes: 25 });
        expect(await turns(extension, tab)).toBe(LETTER);
    });

    it("lets them through when they insist, and from then on everywhere, until this stay is over", async () => {
        const { extension, tab } = await held();
        await extension.press({ type: "anyway", url: LECTURE }, "away.html");
        expect(await turns(extension, tab)).toBe(LECTURE);
        expect(shows(await opens(extension, "https://m.youtube.com/"))).toBe("https://m.youtube.com/");
        expect((await extension.shown()).waiting).toBe("Ten sites wait until you let them through.");
        await extension.press({ type: "stay", minutes: 0 });
        expect((await extension.shown()).waiting).toBe("Eleven sites wait until you let them through.");
        expect(shows(await opens(extension, LECTURE))).toBe(away(LECTURE));
    });

    it("stays where it is when the time is over", async () => {
        const { extension, tab } = await staying(25);
        await extension.goes(tab, LECTURE);
        await extension.passes(26 * MINUTE);
        expect((await extension.shown()).stay).toBeNull();
        expect(shows(tab)).toBe(away(LECTURE));
        expect(await turns(extension, tab)).toBe(LECTURE);
    });

    it("closes a tab that came from nowhere, but no window", async () => {
        const { extension, tab } = await staying(), { chrome } = extension;
        const fresh = await opens(extension, LECTURE);
        expect(shows(fresh)).toBe(away(LECTURE));
        const back = async (from: Tab) => {
            chrome.message.happens({ type: "back" }, { id: ID, url: away(LECTURE), tab: { id: from.id } as chrome.tabs.Tab }, () => undefined);
            await extension.settles();
        };
        await back(fresh);
        expect(chrome.urls()).toEqual([LETTER]);
        await back(tab);
        expect(chrome.urls()).toEqual(["chrome://newtab/"]);
    });

    it("closes such a tab when they press Back in it", async () => {
        const { extension } = await staying(), { chrome } = extension;
        const fresh = await opens(extension, LECTURE);
        await turns(extension, fresh);
        expect(chrome.urls()).toEqual([LETTER]);
    });
});

describe("what Cortex brings up itself", () => {
    it("is let through, both of two pages, however long the site takes to answer", async () => {
        const { extension } = await staying(), { chrome } = extension;
        chrome.slow = true;
        for (const [id, target] of [["int_1", LECTURE], ["int_2", ANOTHER]] as const) await extension.does({ id, target });
        const [one, two] = chrome.opened.map((id) => chrome.tab(id));
        for (const tab of [two, one]) if (tab) chrome.arrives(tab);
        await extension.settles();
        expect(chrome.urls()).toEqual([LETTER, LECTURE, ANOTHER]);
        expect(extension.receipts).toMatchObject([{ status: "succeeded" }, { status: "succeeded" }]);
    });

    it("is let through also if the page sends the tab on, at once or once it is there", async () => {
        const { extension } = await staying(), { chrome } = extension;
        await extension.does({ target: "https://t.test/short" });
        const [, theirs] = chrome.tabs;
        if (!theirs) throw new Error("it was not opened");
        chrome.sends(theirs, "https://t.test/longer");
        chrome.sends(theirs, LECTURE);
        await extension.settles();
        expect(shows(theirs)).toBe(LECTURE);
    });

    it("is let through no longer once they have gone on from there", async () => {
        const { extension } = await staying(), { chrome } = extension;
        await extension.does({ target: "https://t.test/short" });
        const [, theirs] = chrome.tabs;
        if (!theirs) throw new Error("it was not opened");
        await extension.goes(theirs, LETTER);
        chrome.sends(theirs, LECTURE);
        await extension.settles();
        expect(shows(theirs)).toBe(away(LECTURE));
    });

    it("opens no door for anybody else", async () => {
        const { extension } = await staying();
        await extension.does({ target: LECTURE });
        expect(shows(await opens(extension, LECTURE))).toBe(away(LECTURE));
        const [, theirs] = extension.chrome.tabs;
        if (!theirs) throw new Error("it was not opened");
        // In that tab they are on it now, and what they do from there is their affair.
        expect(await extension.goes(theirs, ANOTHER)).toBe(ANOTHER);
        await extension.goes(theirs, LETTER);
        expect(await extension.goes(theirs, LECTURE)).toBe(away(LECTURE));
    });

    it("is let through also if Chrome speaks of the first, empty page of that tab only when it is on its way", async () => {
        const { extension } = await staying(), { chrome } = extension;
        chrome.around = (call, work, [tab]) => {
            if (call === "tabs.update") chrome.committed.happens({ tabId: Number(tab), frameId: 0, url: "about:blank#", transitionType: "link", transitionQualifiers: [] });
            return work();
        };
        await extension.does({ target: LECTURE });
        expect(chrome.urls()).toEqual([LETTER, LECTURE]);
    });

    it("is let through as well if it is on Cortex's own list, but no other page of that site", async () => {
        const { extension, tab } = await staying();
        const day = dayNamed("two Macs");
        await extension.says("DAY_VIEW", { ...day, rev: 1e6, pick_up: [{ id: "talk", title: "A talk", detail: "", href: "https://youtu.be/1", note: null }] });
        expect(shows(await opens(extension, ANOTHER))).toBe(away(ANOTHER));
        await extension.sleeps();
        expect(await extension.goes(tab, LECTURE)).toBe(LECTURE);
    });
});

describe("a site they always let through", () => {
    it("never waits again, in this stay and in the next one, until they want it to", async () => {
        const { extension, tab } = await staying();
        await extension.goes(tab, LECTURE);
        await extension.press({ type: "site", name: "YouTube", waits: false }, "away.html");
        expect(await turns(extension, tab)).toBe(LECTURE);
        await extension.press({ type: "stay", minutes: null });
        await extension.naps();
        await extension.press({ type: "stay", minutes: 25 });
        expect(shows(await opens(extension, ANOTHER))).toBe(ANOTHER);
        const site = async () => (await extension.shown()).sites.find(({ name }) => name === "YouTube");
        expect([await site(), (await extension.shown()).waiting]).toEqual([{ name: "YouTube", waits: "never" }, "Ten sites wait until 15:55."]);
        await extension.press({ type: "site", name: "YouTube", waits: true });
        expect(await site()).toEqual({ name: "YouTube", waits: "yes" });
        expect(shows(await opens(extension, LECTURE))).toBe(away(LECTURE));
    });

    it("can wait again after it was opened anyway", async () => {
        const { extension } = await staying();
        await extension.press({ type: "anyway", url: LECTURE }, "away.html");
        const waits = async () => (await extension.shown()).sites.find(({ name }) => name === "YouTube")?.waits;
        expect(await waits()).toBe("once");
        await extension.press({ type: "site", name: "YouTube", waits: true });
        expect(await waits()).toBe("yes");
        expect(shows(await opens(extension, LECTURE))).toBe(away(LECTURE));
    });

    it("can be chosen before they stay on anything, and is one of the eleven", async () => {
        const extension = await Extension.up();
        await extension.press({ type: "site", name: "Reddit", waits: false });
        await extension.press({ type: "site", name: "https://evil.test/", waits: false });
        expect(await extension.chrome.local.get("let_through")).toEqual({ let_through: ["Reddit"] });
        expect((await extension.shown()).waiting).toBe("Ten sites will wait.");
    });
});

describe("a site of their own", () => {
    const QUESTION = "https://www.zhihu.com/question/1", ANSWER = "https://www.zhihu.com/question/2", COLUMN = "https://zhuanlan.zhihu.com/p/1";
    const listed = async (extension: Extension) => (await extension.shown()).sites.slice(NAMES.length);

    it("waits like the others once they have named it, or pasted the address of a page on it", async () => {
        const { extension, tab } = await staying();
        expect(await extension.press({ type: "another site", address: ANSWER })).toBe(true);
        expect([await listed(extension), (await extension.shown()).waiting]).toEqual([[{ name: "zhihu.com", waits: "yes" }], "Twelve sites wait until you let them through."]);
        for (const address of [QUESTION, COLUMN]) expect(shows(await opens(extension, address))).toBe(away(address));
        expect(await extension.goes(tab, "https://notzhihu.com/")).toBe("https://notzhihu.com/");
        // Through to one of them, and the others go on waiting.
        await extension.press({ type: "anyway", url: QUESTION }, "away.html");
        expect([await listed(extension), shows(await opens(extension, COLUMN))]).toEqual([[{ name: "zhihu.com", waits: "once" }], COLUMN]);
        expect(shows(await opens(extension, LECTURE))).toBe(away(LECTURE));
    });

    it("leaves whoever is on it at that moment where they are", async () => {
        const { extension, tab } = await staying(0, QUESTION);
        await extension.press({ type: "another site", address: "zhihu.com" });
        expect(await extension.goes(tab, ANSWER)).toBe(ANSWER);
        expect(shows(await opens(extension, ANSWER))).toBe(away(ANSWER));
    });

    it("is remembered for the next time, also by another worker", async () => {
        const extension = await Extension.up();
        await extension.press({ type: "another site", address: "zhihu.com" });
        expect((await extension.shown()).waiting).toBe("Twelve sites will wait.");
        await extension.naps();
        await extension.press({ type: "stay", minutes: 0 });
        expect(shows(await opens(extension, QUESTION))).toBe(away(QUESTION));
    });

    it("goes from the list when they begin anew after they have let it through, and until then can wait again", async () => {
        const { extension } = await staying();
        await extension.press({ type: "another site", address: "zhihu.com" });
        await extension.press({ type: "site", name: "zhihu.com", waits: false });
        expect([await listed(extension), shows(await opens(extension, QUESTION))]).toEqual([[{ name: "zhihu.com", waits: "never" }], QUESTION]);
        await extension.press({ type: "site", name: "zhihu.com", waits: true });
        expect(await listed(extension)).toEqual([{ name: "zhihu.com", waits: "yes" }]);
        await extension.press({ type: "site", name: "zhihu.com", waits: false });
        await extension.press({ type: "site", name: "Reddit", waits: false });
        await extension.press({ type: "stay", minutes: 25 });
        expect([await listed(extension), await extension.chrome.local.get(["own_sites", "let_through"])]).toEqual([[], { own_sites: [], let_through: ["Reddit"] }]);
        expect(shows(await opens(extension, QUESTION))).toBe(QUESTION);
    });

    it("is not named twice, and one that everybody knows is meant by its address as well", async () => {
        const { extension } = await staying();
        for (const address of ["zhihu.com", "https://www.zhihu.com/", "youtube.com"]) await extension.press({ type: "another site", address });
        expect((await listed(extension)).map(({ name }) => name)).toEqual(["zhihu.com"]);
        await extension.press({ type: "site", name: "YouTube", waits: false });
        await extension.press({ type: "another site", address: "https://youtu.be/1" });
        expect(await extension.chrome.local.get("let_through")).toEqual({ let_through: [] });
        expect(shows(await opens(extension, LECTURE))).toBe(away(LECTURE));
    });

    it("is none if nobody can tell which one is meant", async () => {
        const { extension } = await staying();
        for (const address of ["", "hello world", "zhihu", "localhost:3000", "192.168.0.1", "co.uk", "chrome://settings"]) {
            expect(await extension.press({ type: "another site", address })).toBe(false);
        }
        expect(await extension.chrome.local.get("own_sites")).toEqual({});
    });
});

describe("the end", () => {
    it("comes when they let go", async () => {
        const { extension, tab } = await staying(25);
        await extension.press({ type: "stay", minutes: null });
        expect((await extension.shown()).stay).toBeNull();
        expect(extension.chrome.alarms.has("stay-over")).toBe(false);
        expect(await extension.goes(tab, LECTURE)).toBe(LECTURE);
        expect(await extension.chrome.local.get("staying")).toEqual({});
    });

    it("comes when the time is over, and not before, also if the worker sleeps then", async () => {
        const { extension } = await staying(25);
        await extension.passes(25 * MINUTE - 1_000);
        expect((await extension.shown()).stay).toMatchObject({ until: "15:55" });
        await extension.sleeps();
        await extension.passes(1_000);
        expect((await extension.shown()).stay).toBeNull();
    });

    it("comes also if the browser was closed when it was due", async () => {
        const { extension } = await staying(25);
        await extension.sleeps();
        vi.setSystemTime(Date.now() + 26 * MINUTE);
        await extension.restarts();
        expect((await extension.shown()).stay).toBeNull();
    });

    it("comes although Chrome has lost its alarm", async () => {
        const { extension } = await staying(25);
        await extension.restarts();
        await extension.meets();
        await extension.passes(25 * MINUTE);
        expect((await extension.shown()).stay).toBeNull();
    });

    it("does not come by the clock of an earlier time", async () => {
        const { extension } = await staying(25);
        await extension.press({ type: "stay", minutes: 0 });
        await extension.passes(26 * MINUTE);
        expect((await extension.shown()).stay).toMatchObject({ until: "" });
    });
});

it("is still known after one bad moment of the disk", async () => {
    const { extension, tab } = await staying();
    await extension.sleeps();
    extension.chrome.refuses("storage.local.get", "the disk is busy");
    await extension.wakes();
    extension.chrome.works();
    expect(await extension.goes(tab, LECTURE)).toBe(away(LECTURE));
});

it("goes on after something went wrong, and says so in the log", async () => {
    const { extension, tab } = await staying();
    extension.chrome.refuses("tabs.update", "the tab is being dragged");
    await extension.goes(tab, LECTURE);
    extension.chrome.works();
    expect(extension.log).toEqual(["[cortex] staying on it went wrong: Error: the tab is being dragged"]);
    expect(shows(await opens(extension, LECTURE))).toBe(away(LECTURE));
});

it("does not hold up what Cortex does", async () => {
    const { extension } = await staying();
    extension.line.say("INTERVENTION_APPLY", await toDo({ id: "int_1", target: LECTURE, epoch: EPOCH }));
    extension.chrome.open(ANOTHER);
    await extension.settles();
    expect(extension.receipts).toMatchObject([{ status: "succeeded" }]);
    expect(extension.chrome.urls().sort()).toEqual([away(ANOTHER), LETTER, LECTURE].sort());
});

describe("a day that is erased", () => {
    const erases = (extension: Extension, first: number, until: number) =>
        extension.says("FORGET_DAYS", { between: [[first, until]] }, { correlation_id: "ask_1" });
    const waits = async (extension: Extension) => (await extension.shown()).sites.find(({ name }) => name === "YouTube")?.waits;

    it("takes with it where they went although they wanted to stay. The stay itself goes on", async () => {
        const { extension } = await staying(25), began = Date.now();
        await extension.press({ type: "anyway", url: LECTURE });
        await erases(extension, began - 60 * MINUTE, began - 30 * MINUTE);
        expect(await waits(extension)).toBe("once");
        await erases(extension, began - 60 * MINUTE, Date.now() + 1);
        expect([await waits(extension), (await extension.shown()).stay?.ends]).toEqual(["yes", began + 25 * MINUTE]);
    });

    it("sends nobody away from the page they are on, also if they had gone there anyway", async () => {
        const { extension, tab } = await staying();
        await extension.press({ type: "anyway", url: LECTURE });
        expect(await extension.goes(tab, LECTURE)).toBe(LECTURE);
        await erases(extension, Date.now() - 60 * MINUTE, Date.now() + 1);
        await extension.says("DAY_VIEW", { ...dayNamed("two Macs"), rev: 1e7 });
        expect(await extension.goes(tab, ANOTHER)).toBe(ANOTHER);
        expect(shows(await opens(extension, LECTURE)), "from anywhere else it waits again").toBe(away(LECTURE));
    });
});

describe("which site an address belongs to", () => {
    it.each([
        ["https://www.youtube.com/watch?v=1", "YouTube"], ["https://youtu.be/1", "YouTube"], ["http://m.facebook.com/", "Facebook"],
        ["https://twitter.com/x", "X"], ["https://x.com/", "X"], ["https://old.reddit.com/r/", "Reddit"],
        ["https://netflix.com.example.org/", null], ["https://notyoutube.com/", null], ["https://example.org/youtube.com", null],
        ["https://box.com/", null], ["chrome://newtab/", null], ["about:blank", null], ["", null],
        // What people need at work.
        ["https://developers.facebook.com/docs/", null], ["https://business.facebook.com/", null], ["https://dev.twitch.tv/docs", null],
        ["https://developer.x.com/en", null], ["https://docs.x.com/", null], ["https://api.twitter.com/1", null], ["https://music.youtube.com/", null],
        ["https://developers.tiktok.com/", null], ["https://www.developers.facebook.com/", null],
    ])("%s: %s", (address, site) => {
        expect(siteOf(address)).toBe(site);
    });

    it("can be one that somebody has named, with everything below it but for work", () => {
        const own = ["qq.com", "old.reddit.com"];
        expect(["https://v.qq.com/x", "https://docs.qq.com/sheet", "https://qq.com.example.org/", "https://old.reddit.com/", "https://www.reddit.com/"].map((address) => siteOf(address, own)))
            .toEqual(["qq.com", null, null, "old.reddit.com", "Reddit"]);
    });

    it.each([
        ["zhihu.com", "zhihu.com"], ["  https://www.zhihu.com/question/1?a=b ", "zhihu.com"], ["m.weibo.cn", "weibo.cn"], ["News.YCombinator.com", "news.ycombinator.com"],
        ["bbc.co.uk", "bbc.co.uk"], ["youtube.com", "YouTube"], ["twitter.com/home", "X"], ["music.youtube.com", "music.youtube.com"], ["http://example.org:8080/", "example.org"],
        ["co.uk", null], ["com.cn", null], ["youtube", null], ["127.0.0.1", null], ["[::1]", null], ["file:///etc/hosts", null], ["example..org", null], ["what is this", null], [" ", null],
    ])("somebody who types %j means %s", (typed, site) => {
        expect(meant(typed)).toBe(site);
    });

    it("names eleven of them, as people do", () => {
        expect(NAMES).toEqual(["9GAG", "BuzzFeed", "Facebook", "Instagram", "Netflix", "Reddit", "TikTok", "Tumblr", "Twitch", "X", "YouTube"]);
    });
});
