import { afterEach, describe, expect, it, vi } from "vitest";
import type { Reading } from "../../between/messages";
import { Site } from "../support/site";

let site: Site;
async function open(address: string, content = ""): Promise<void> {
    site = new Site(address, content);
    await site.run("reading");
}
afterEach(() => { site.close(); });

const said = (): Reading[] => site.reports.flatMap((report) => (report.type === "reading" ? [report.reading] : []));

function video(at: number, of: number, size = 100): HTMLVideoElement {
    const element = document.createElement("video");
    for (const [name, value] of Object.entries({ duration: of, currentTime: at, clientWidth: size, clientHeight: size })) {
        Object.defineProperty(element, name, { configurable: true, writable: true, value });
    }
    document.body.append(element);
    return element;
}

function scrolled(height: number, top: number): void {
    vi.spyOn(document.documentElement, "scrollHeight", "get").mockReturnValue(height);
    vi.stubGlobal("innerHeight", 1_000);
    vi.stubGlobal("scrollY", top);
}

const LECTURE = "https://www.youtube.com/watch?v=abc&t=5";

describe("how far somebody is", () => {
    it("is told every fifteen seconds while the page is in front", async () => {
        await open(LECTURE);
        document.title = "(3) Lecture 4 - YouTube";
        const lecture = video(600, 3_600);
        site.passes(15_000);
        lecture.currentTime = 615;
        site.passes(15_000);
        expect(said()).toMatchObject([
            { site: "youtube", what: "video", title: "Lecture 4", url: LECTURE, place: { kind: "video", at: 600, of: 3_600 }, seconds: 15 },
            { place: { at: 615 }, seconds: 30 },
        ]);
        expect(said()[1]?.since).toBe(said()[0]?.since);
    });

    it("is told once more when they look away, and then no more", async () => {
        await open(LECTURE);
        video(600, 3_600);
        site.passes(20_000);
        site.hide();
        expect(said()).toHaveLength(2);
        expect(vi.getTimerCount()).toBe(0);
        site.passes(600_000);
        expect(said()).toHaveLength(2);
        site.show();
        site.passes(15_000);
        // The time in the background does not count.
        expect(said().at(-1)).toMatchObject({ seconds: 35 });
    });

    it("is not told of somebody who only passes by", async () => {
        await open(LECTURE);
        video(1, 3_600);
        site.passes(4_000);
        site.hide();
        expect(said()).toEqual([]);
    });

    it("is told of the page that is left, and begins anew on the next", async () => {
        await open(LECTURE);
        const first = video(600, 3_600);
        site.passes(10_000);
        site.goes("https://www.youtube.com/watch?v=next");
        first.currentTime = 0;
        site.passes(15_000);
        expect(said()).toMatchObject([{ url: LECTURE, seconds: 10, place: { at: 600 } }, { url: "https://www.youtube.com/watch?v=next", place: { at: 0 } }]);
        expect(said()[1]?.since).toBeGreaterThan(said()[0]?.since ?? Infinity);
        expect(vi.getTimerCount()).toBe(1);
    });

    it("goes on with the same page when only a place in it changes", async () => {
        await open("https://requests.readthedocs.io/en/latest/");
        scrolled(5_000, 1_000);
        site.passes(10_000);
        site.goes("https://requests.readthedocs.io/en/latest/#advanced");
        site.passes(20_000);
        expect(new Set(said().map(({ since }) => since)).size).toBe(1);
        expect(said().at(-1)).toMatchObject({ url: "https://requests.readthedocs.io/en/latest/#advanced", seconds: 30, place: { kind: "scroll", percent: 25 } });
    });

    it.each([["the place", (step: number) => `https://requests.readthedocs.io/en/latest/#line-${step}`], ["the page", (step: number) => `https://requests.readthedocs.io/en/latest/?line=${step}`]])(
        "is not told more often because a site writes %s into its address with every line", async (_, address) => {
            await open("https://requests.readthedocs.io/en/latest/");
            scrolled(5_000, 1_000);
            for (let step = 0; step < 100; step += 1) {
                site.goes(address(step));
                site.passes(50);
            }
            expect(said()).toEqual([]);
            site.passes(15_000);
            expect(said()).toHaveLength(1);
        });

    it("has one clock, however many pages somebody goes through", async () => {
        await open(LECTURE);
        for (let page = 0; page < 20; page += 1) site.goes(`https://www.youtube.com/watch?v=${page}`);
        expect(vi.getTimerCount()).toBe(1);
        video(600, 3_600);
        site.passes(15_000);
        expect(said()).toHaveLength(1);
        site.hide();
        expect([said().length, vi.getTimerCount()]).toEqual([2, 0]);
    });

    it("begins to look when the site leads to a page for learning, and stops when it leads away", async () => {
        await open("https://www.youtube.com/feed/subscriptions");
        video(600, 3_600);
        expect(vi.getTimerCount()).toBe(0);
        site.goes(LECTURE);
        expect(vi.getTimerCount()).toBe(1);
        site.goes("https://www.youtube.com/");
        expect(vi.getTimerCount()).toBe(0);
        // Nor does it begin again when they come back to that other page.
        site.hide();
        site.show();
        expect(vi.getTimerCount()).toBe(0);
    });

    it("begins anew as long as Cortex does not take it, and counts from there once it does", async () => {
        await open(LECTURE);
        video(600, 3_600);
        site.passes(15_000);
        site.chrome.answers = () => false;
        for (let look = 0; look < 4; look += 1) { site.passes(15_000); await site.settles(); }
        site.chrome.answers = () => true;
        site.passes(15_000);
        await site.settles();
        site.passes(15_000);
        // The first time it was refused was that of the whole visit, and each visit after that was one of its own.
        expect(said().map(({ seconds }) => seconds)).toEqual([15, 30, 15, 15, 15, 15, 30]);
        const visits = said().map(({ since }) => since);
        expect(new Set(visits).size).toBe(5);
        expect(visits.at(-1)).toBe(visits.at(-2));
        expect(vi.getTimerCount()).toBe(1);
    });

    it("does not begin anew for an answer about a page they have left since", async () => {
        await open(LECTURE);
        video(600, 3_600);
        site.chrome.answers = () => false;
        site.passes(10_000);
        site.goes("https://www.youtube.com/watch?v=next");
        site.passes(8_000);
        await site.settles();
        site.passes(7_000);
        expect(said().at(-1)).toMatchObject({ url: "https://www.youtube.com/watch?v=next", seconds: 15 });
    });

    it("is told no longer once the extension is gone", async () => {
        await open(LECTURE);
        video(600, 3_600);
        site.passes(15_000);
        // Nobody answers any more, and that is no reason to begin anew.
        site.chrome.answers = () => false;
        site.leftAlone();
        site.passes(15_000);
        await site.settles();
        expect([said().length, vi.getTimerCount()]).toEqual([1, 0]);
        site.hide();
        site.show();
        site.goes("https://www.youtube.com/watch?v=next");
        site.passes(60_000);
        expect([said().length, vi.getTimerCount()]).toEqual([1, 0]);
    });
});

describe("the place on a page", () => {
    it("is that of the big video, not of a preview, a clip or a stream", async () => {
        await open(LECTURE);
        video(5, 900, 20); video(600, 3_600, 400); video(1, 30, 900); video(1, Infinity, 900); video(1, Number.NaN, 900);
        site.passes(15_000);
        expect(said()).toMatchObject([{ place: { at: 600, of: 3_600 } }]);
    });

    it("is unknown without a video, and then nothing is said", async () => {
        await open(LECTURE);
        site.passes(60_000);
        expect(said()).toEqual([]);
    });

    it("is how far one has read where there is no video in a course", async () => {
        await open("https://www.coursera.org/learn/x/supplement/1");
        scrolled(3_000, 1_000);
        site.passes(15_000);
        expect(said()).toMatchObject([{ what: "course_lecture", place: { kind: "scroll", percent: 50 } }]);
    });

    it("is nothing on a page that fits into the window", async () => {
        await open("https://developer.mozilla.org/en-US/docs/Web");
        scrolled(1_100, 0);
        site.passes(60_000);
        expect(said()).toEqual([]);
    });

    it("is the cell one is in", async () => {
        await open("https://colab.research.google.com/drive/1", '<div class="cell"></div><div class="cell focused"></div><div class="cell"></div>');
        site.passes(15_000);
        expect(said()).toMatchObject([{ what: "notebook", place: { kind: "cell", at: 2, of: 3 } }]);
    });
});

describe("nothing is said", () => {
    it.each([
        ["https://www.youtube.com/feed/subscriptions"], ["https://www.udemy.com/user/edit-profile/"], ["https://www.coursera.org/account-settings"],
        ["https://learning.edx.org/login"], ["https://docs.google.com/document/d/1/edit"],
    ])("on a page that is not for learning, or that is private: %s", async (address) => {
        await open(address);
        video(600, 3_600);
        scrolled(5_000, 1_000);
        site.passes(60_000);
        expect(said()).toEqual([]);
    });

    it("while the page asks for a password", async () => {
        await open("https://www.khanacademy.org/math", '<input type="password">');
        Object.defineProperty(document.querySelector("input"), "offsetWidth", { value: 100 });
        video(600, 3_600);
        site.passes(60_000);
        expect(said()).toEqual([]);
    });

    it("in a private window", async () => {
        site = new Site(LECTURE);
        site.chrome.seen.extension.inIncognitoContext = true;
        await site.run("reading");
        video(600, 3_600);
        site.passes(60_000);
        expect([said(), vi.getTimerCount()]).toEqual([[], 0]);
    });
});
