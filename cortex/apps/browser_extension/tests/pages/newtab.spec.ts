import { afterEach, describe, expect, it, vi } from "vitest";
import { dayNamed, DAYS, FILE, FILE_ROW, GOAL } from "../support/documents";
import { Ours } from "../support/page";

let page: Ours;
afterEach(() => { page.close(); });

async function open(day: string | null = "two Macs", change = {}): Promise<void> {
    page = new Ours(day ?? undefined);
    if (day) await page.day(day, change);
    await page.stands();
    await page.run("newtab");
}
const veil = () => document.querySelector(".veil");
const under = () => document.querySelector(".now p")?.textContent ?? "";

describe("a new tab", () => {
    it("asks nobody what to draw, and says of which build it is", async () => {
        await open();
        expect(page.chrome.told).toEqual([{ type: "look", build: BUILD }]);
        expect(page.title).toBe(GOAL);
    });

    it.each(Object.keys(DAYS))("draws the day: %s", async (name) => {
        await open(name);
        const { title, detail, quieted, told = [], week = [] } = dayNamed(name);
        expect(page.title).toBe(title);
        expect(under()).toBe(quieted?.kind === "quiet" ? "No suggestions until 15:45." : detail);
        expect(document.querySelectorAll("svg.page")).toHaveLength(1);
        expect(document.querySelectorAll(".week li")).toHaveLength(week.length > 1 ? week.length : 0);
        expect([...document.querySelectorAll(".evening .under")].map(({ textContent }) => textContent)).toEqual(told);
        expect(page.parted).toBe(quieted?.kind === "pause" || quieted?.kind === "day");
    });

    it("keeps no words anywhere but where the worker has put them", async () => {
        await open();
        expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toMatch(/parser|Mac/);
    });

    it("carries on with one thing, or with all of them", async () => {
        await open();
        await page.press(FILE_ROW);
        await page.press("Continue from Mac Studio");
        expect(page.told).toEqual([{ type: "pick up", act: { ids: ["file"] } }, { type: "pick up", act: { ids: ["file", "paper", "talk"] } }]);
    });

    it("pauses and resumes", async () => {
        await open();
        await page.press("Pause", "Today");
        await page.day("paused");
        await page.press("Resume");
        expect(page.told).toEqual([{ type: "pause", act: { kind: "day" } }, { type: "pause", act: { kind: "resume" } }]);
    });

    it("does not ask again by itself what somebody has left open, once a pause is over that came from somewhere else", async () => {
        await open();
        await page.press("Pause");
        await page.day("paused", { rev: 1e6 });
        expect(page.buttons).toContain("Resume");
        await page.day("two Macs", { rev: 1e6 + 1 });
        expect([page.buttons.includes("Pause"), page.buttons.includes("15 min")]).toEqual([true, false]);
    });

    it.each([["short", "写作", false], ["long in Chinese", "把分布式系统那一章写完并且把参考文献再检查一遍然后交给编辑", true], ["just as long in English", "finish the section and the references again", false]])(
        "gives a goal the room it needs: %s", async (_, title, long) => {
            await open("two Macs", { title });
            const headline = document.querySelector("h1");
            expect([headline?.className, headline?.title]).toEqual(long ? ["headline long", title] : ["headline", ""]);
        });
});

describe("the evening", () => {
    const { begin, told = [] } = dayNamed("day ended"), OFFER = `${begin?.title}${begin?.detail}`, NOTE = `${begin?.title}${dayNamed("tomorrow is set").begin?.note}`;
    const evening = () => [...document.querySelectorAll(".evening > p, .evening .line")].map(({ textContent }) => textContent);

    it("tells under the lines what the day was like, and lets one say where tomorrow begins", async () => {
        await open("day ended");
        expect(evening()).toEqual([...told, OFFER]);
        expect(document.querySelector("svg.page ~ .foot .evening")).not.toBeNull();
        await page.press(OFFER);
        await page.press(OFFER);
        expect(page.told).toEqual([{ type: "pick up", act: { ids: [begin?.id], tomorrow: true } }]);
        await page.day("tomorrow is set", { rev: 1e6 });
        expect(evening()).toEqual([...told, NOTE]);
    });

    it("stays true without Cortex, but then nobody can say where tomorrow begins", async () => {
        await open("day ended");
        await page.stands({ link: "down" });
        expect([page.title, evening(), page.buttons]).toEqual(["Cortex isn’t running on this Mac.", told, ["Start Cortex"]]);
        await page.day("tomorrow is set", { rev: 1e6 });
        expect(evening()).toEqual([...told, NOTE]);
    });

    it("is over in the morning", async () => {
        await open("day ended");
        await page.passes(12 * 3_600_000);
        expect([page.title, evening()]).toEqual(["Nothing yet today.", []]);
    });
});

it("follows the window when that is made wider or narrower", async () => {
    await open();
    const width = () => document.querySelector("svg.page")?.getAttribute("viewBox")?.split(" ")[2];
    expect(width()).toBe("1280");
    vi.spyOn(document.documentElement, "clientWidth", "get").mockReturnValue(900);
    window.dispatchEvent(new Event("resize"));
    await page.settle();
    expect(width()).toBe("900");
});

describe("before anybody knows whether Cortex is there", () => {
    it("there are the lines, and not a word: somebody may be looking on", async () => {
        page = new Ours();
        await page.day("two Macs");
        await page.run("newtab");
        expect(document.querySelectorAll("svg.page .stay")).toHaveLength(1);
        expect([...document.querySelectorAll("svg text")].map(({ textContent }) => textContent).filter(Boolean)).toEqual(dayNamed("two Macs").table.ticks?.map(({ label }) => label));
        expect([page.title, page.buttons, document.querySelectorAll(".rows li, .week li").length]).toEqual(["Your day", [], 0]);
        await page.stands();
        expect(page.title).toBe(GOAL);
    });
});

describe("the line of the day", () => {
    it("draws itself once, on the first look of the day", async () => {
        await open();
        expect(veil()).not.toBeNull();
        await page.passes(1_000);
        expect(veil()).toBeNull();
        await page.run("newtab");
        expect(veil()).toBeNull();
        const next = 86_400_000;
        vi.setSystemTime(Date.now() + next);
        await page.run("newtab");
        // There is nothing to draw yet, so the look is not spent.
        expect(veil()).toBeNull();
        const day = dayNamed("two Macs");
        const later = JSON.parse(JSON.stringify(day).replace(/\b1[78]\d{11}\b/g, (at) => String(Number(at) + next))) as typeof day;
        await page.day("two Macs", { ...later, day: "2026-12-23" });
        expect(veil()).not.toBeNull();
    });

    it("waits until somebody looks", async () => {
        page = new Ours();
        await page.day("two Macs");
        await page.stands();
        await page.look(false);
        await page.run("newtab");
        expect(veil()).toBeNull();
        await page.look(true);
        expect(veil()).not.toBeNull();
    });
});

describe("at rest", () => {
    it("moves the marker at the full minute, and does nothing else", async () => {
        await open();
        await page.passes(1_000);
        const marker = () => Number(document.querySelector("svg.page .now")?.getAttribute("x"));
        const before = marker(), { length } = page.chrome.told;
        expect(vi.getTimerCount()).toBe(1);
        await page.passes(30 * 60_000);
        expect(marker()).toBeGreaterThan(before);
        expect([vi.getTimerCount(), page.chrome.told.length]).toEqual([1, length]);
    });

    it("stands still while nobody can see it", async () => {
        await open();
        await page.passes(1_000);
        await page.look(false);
        expect(vi.getTimerCount()).toBe(0);
        await page.look(true);
        expect(vi.getTimerCount()).toBe(1);
    });

    it("turns the page over at four in the morning", async () => {
        await open();
        await page.passes(13 * 3_600_000);
        expect(page.title).toBe("Nothing yet today.");
    });
});

describe("while somebody else looks on", () => {
    const own = dayNamed("two Macs");
    const isSilent = () => {
        const names = (own.table.lanes ?? []).map(({ label }) => label), facts = (own.table.underlined ?? []).map(({ text }) => text);
        expect(facts.length).toBeGreaterThan(0);
        for (const word of [own.title, own.detail ?? "?", ...names, ...facts, ...(own.pick_up ?? []).map(({ title }) => title)]) expect(document.body.innerHTML).not.toContain(word);
        expect(document.querySelector(".day .under")?.getAttribute("d")).toBe("");
    };

    it("the day has nothing private in it, says why, and is drawn like any other", async () => {
        const { title, detail, table, week = [] } = dayNamed("screen shared");
        await open("screen shared");
        await page.stands({ hide_words: true });
        expect([page.title, under()]).toEqual([title, detail]);
        const names = (table.lanes ?? []).map(({ label, note }) => (note ? `${label}, ${note}` : label));
        expect([...document.querySelectorAll("svg.page .name")].map(({ textContent }) => textContent)).toEqual(names);
        expect(document.querySelectorAll(".week li")).toHaveLength(week.length);
        isSilent();
    });

    it("the words of the day before that are left out, if the new one could not be written", async () => {
        await open();
        await page.stands({ hide_words: true });
        expect([page.title, under(), document.querySelectorAll(".week li, .rows li").length]).toEqual(["Your day", "", 0]);
        isSilent();
    });

    it("the page still says whether Cortex is there, in its own words", async () => {
        await open("screen shared");
        await page.stands({ link: "down" });
        expect(page.title).toBe("Cortex isn’t running on this Mac.");
    });
});

describe("without Cortex", () => {
    it("the day as it was last known stays, with what this browser can open by itself", async () => {
        await open();
        await page.stands({ link: "down" });
        expect(page.title).toBe(GOAL);
        expect(page.text).toContain("Cortex isn’t running on this Mac.");
        expect(page.text).not.toContain(FILE);
        expect(document.querySelectorAll(".rows a")).toHaveLength(2);
        expect(page.buttons).toEqual(["Start Cortex"]);
        await page.press("Start Cortex");
        expect(page.told).toEqual([{ type: "start" }]);
    });

    it("the headline says so where there is no goal", async () => {
        await open("no goal");
        await page.stands({ link: "down" });
        expect(page.title).toBe("Cortex isn’t running on this Mac.");
    });

    it.each([["unlinked", "Set it up"], ["refused", "Open Cortex"], ["outdated", "Get the latest"]] as const)("there is always a way on: %s", async (link, button) => {
        await open(null);
        await page.stands({ link });
        page.chrome.window();
        await page.press(button);
        expect([page.told.length, page.chrome.urls().filter((url) => url.endsWith("/setup.html")).length]).toEqual(link === "refused" ? [1, 0] : [0, 1]);
    });

    it("no pause is shown that nobody keeps any more", async () => {
        await open("paused");
        await page.stands({ link: "down" });
        expect(page.buttons).toEqual(["Start Cortex"]);
        expect(document.querySelector("svg.page .held")).toBeNull();
        // The mark is parted all the same, for nothing is measured.
        expect(page.parted).toBe(true);
    });
});

describe("a person who wants their browser's own new tab", () => {
    /** Our page is in a tab of its own, and behind another one. */
    async function behind(): Promise<() => (string | undefined)[]> {
        page = new Ours();
        page.chrome.here = page.chrome.window("chrome://newtab/");
        page.chrome.open("https://example.org/letter");
        await page.newTab(false);
        await page.run("newtab");
        return () => page.chrome.urls();
    }

    it("gets it, nothing of ours is drawn, and no other tab is touched", async () => {
        const urls = await behind();
        expect(urls()).toEqual(["chrome://new-tab-page/", "https://example.org/letter"]);
        expect(page.text).toBe("");
    });

    it("gets it in the tabs that are open as well, as soon as they say so", async () => {
        page = new Ours();
        page.chrome.here = page.chrome.window("chrome://newtab/");
        await page.day("two Macs");
        await page.stands();
        await page.run("newtab");
        await page.newTab(false);
        expect(page.chrome.urls()).toEqual(["chrome://new-tab-page/"]);
    });

    it("is not sent round in circles where that leads back here", async () => {
        await behind();
        const { length } = page.chrome.here?.pages ?? [];
        await page.run("newtab");
        expect(page.chrome.here?.pages).toHaveLength(length);
    });
});
