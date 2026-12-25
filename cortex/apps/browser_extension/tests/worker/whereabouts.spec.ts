/** Which page is in front: said when that changes, and to nobody who does not want to hear it. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { digestOf } from "../../worker/address";
import type { Chrome } from "../support/chrome";
import { dayNamed } from "../support/documents";
import { Extension } from "../support/extension";

afterEach(() => { vi.useRealTimers(); });

const LETTER = "https://example.org/letter", LECTURE = "https://www.youtube.com/watch?v=1", NEXT = "https://www.youtube.com/watch?v=2";
const SECOND = 1_000;

/** Everything that was said about it, in short: a title and its site, or "nothing". */
const said = (extension: Extension) => extension.heard("IN_FRONT").map(({ payload }) => {
    const { tab } = payload as { readonly tab?: { readonly title: string; readonly url: string } };
    return tab ? `${tab.title} (${tab.url})` : "nothing";
});
const looks = ({ chrome }: Extension) => chrome.calls.filter((call) => call === "windows.getLastFocused").length;
const day = (name: string, rev: number) => ({ ...dayNamed(name), rev });

/** Somebody is writing a letter, and Cortex has heard of it a while ago. */
async function writing() {
    const extension = new Extension(), letter = extension.chrome.window(LETTER);
    letter.title = "A letter";
    await extension.wakes();
    await extension.meets({ day: day("two Macs", 1) });
    await extension.passes(2 * SECOND);
    return { extension, letter, chrome: extension.chrome };
}

/** The next look takes three seconds. */
function takesLong(chrome: Chrome): void {
    let next = true;
    chrome.around = async (call, work) => {
        const answer = await work();
        if (call === "windows.getLastFocused" && next) {
            next = false;
            await new Promise((resolve) => { setTimeout(resolve, 3 * SECOND); });
        }
        return answer;
    };
}

it("is said as soon as Cortex has said how the day stands, and in it is what Cortex may know of every tab", async () => {
    const extension = new Extension(), tab = extension.chrome.window(`${LECTURE}&token=abc`);
    tab.title = "Lecture 4 - YouTube";
    await extension.wakes();
    await extension.meets({ day: null });
    expect(said(extension)).toEqual([]);
    await extension.says("DAY_VIEW", dayNamed("two Macs"));
    // How long ago somebody was in it is another number every second, so that is not in here.
    expect(extension.heard("IN_FRONT").map(({ payload }) => payload)).toEqual([{
        tab: {
            tab_id: tab.id, title: "Lecture 4 - YouTube", url: "https://www.youtube.com", page: await digestOf(`${LECTURE}&token=abc`),
            tab_type: "video", is_active: true,
        },
    }]);
});

describe("is said again when", () => {
    it("somebody goes to another tab, and back", async () => {
        const { extension, chrome, letter } = await writing();
        chrome.open(LECTURE).title = "Lecture 1";
        await extension.passes(2 * SECOND);
        chrome.look(letter);
        await extension.settles();
        expect(said(extension).slice(1)).toEqual(["Lecture 1 (https://www.youtube.com)", "A letter (https://example.org)"]);
    });

    it("they follow a link, or a tab is closed and another one is there", async () => {
        const { extension, chrome, letter } = await writing();
        await extension.goes(letter, "https://example.net/answer");
        await extension.passes(2 * SECOND);
        const lecture = chrome.open(LECTURE);
        await extension.passes(2 * SECOND);
        chrome.close(lecture);
        await extension.settles();
        expect(said(extension).slice(1)).toEqual(["example.net (https://example.net)", "www.youtube.com (https://www.youtube.com)", "example.net (https://example.net)"]);
    });

    it("they go to another window, or to another program, and come back", async () => {
        const { extension, chrome, letter } = await writing();
        const other = chrome.window("https://example.net/");
        await extension.passes(2 * SECOND);
        chrome.leaves();
        await extension.passes(2 * SECOND);
        chrome.returns();
        await extension.passes(2 * SECOND);
        chrome.look(letter);
        await extension.passes(2 * SECOND);
        chrome.look(other);
        await extension.settles();
        const [elsewhere, there] = ["example.net (https://example.net)", "A letter (https://example.org)"];
        expect(said(extension).slice(1)).toEqual([elsewhere, "nothing", elsewhere, there, elsewhere]);
    });

    it("the page finds its title, which some do long after they have loaded, and at another address without loading at all", async () => {
        const { extension, chrome, letter } = await writing();
        chrome.go(letter, LECTURE);
        await extension.passes(3 * SECOND);
        chrome.names(letter, "Lecture 1");
        await extension.passes(20 * SECOND);
        chrome.slides(letter, NEXT);
        await extension.passes(2 * SECOND);
        chrome.names(letter, "Lecture 2");
        await extension.settles();
        const site = "(https://www.youtube.com)";
        expect(said(extension).slice(1)).toEqual([`www.youtube.com ${site}`, `Lecture 1 ${site}`, `Lecture 2 ${site}`]);
        expect(extension.heard("IN_FRONT").at(-1)?.payload).toMatchObject({ tab: { page: await digestOf(NEXT) } });
    });

    it("they say of the site they are on that it draws them away", async () => {
        const { extension } = await writing();
        await extension.press({ type: "another site", address: LETTER });
        await extension.passes(2 * SECOND);
        await extension.press({ type: "site", name: "example.org", waits: false });
        await extension.passes(2 * SECOND);
        expect(extension.heard("IN_FRONT").map(({ payload }) => (payload as { tab: { tab_type: string } }).tab.tab_type)).toEqual(["other", "entertainment", "other"]);
    });

    it("the page finds its title nine seconds after it has come", async () => {
        const { extension, chrome, letter } = await writing();
        chrome.go(letter, LECTURE);
        await extension.passes(9 * SECOND);
        chrome.names(letter, "Lecture 1");
        await extension.settles();
        expect(said(extension).at(-1)).toBe("Lecture 1 (https://www.youtube.com)");
    });
});

describe("is not said when", () => {
    it("the page writes into its address, however often", async () => {
        const { extension, chrome, letter } = await writing();
        for (let place = 1; place <= 60; place += 1) {
            chrome.slides(letter, `${LETTER}?place=${place}`);
            await extension.passes(SECOND / 2);
        }
        expect(said(extension)).toHaveLength(1);
        // The next word names the page by the address it has then.
        chrome.names(letter, "Another letter");
        chrome.leaves();
        await extension.passes(2 * SECOND);
        chrome.returns();
        await extension.settles();
        expect(extension.heard("IN_FRONT").at(-1)?.payload).toMatchObject({ tab: { title: "Another letter", page: await digestOf(`${LETTER}?place=60`) } });
    });

    it("a page counts its letters in its title", async () => {
        const { extension, chrome, letter } = await writing();
        for (let letters = 1; letters <= 20; letters += 1) {
            await extension.passes(2 * SECOND);
            chrome.names(letter, `(${letters}) A letter`);
        }
        await extension.passes(2 * SECOND);
        expect(said(extension)).toHaveLength(1);
        // Whoever goes away and comes back finds it as it is by then.
        chrome.leaves();
        await extension.passes(2 * SECOND);
        chrome.returns();
        await extension.settles();
        expect(said(extension).at(-1)).toBe("(20) A letter (https://example.org)");
    });

    it("something happens in a tab behind", async () => {
        const { extension, chrome } = await writing(), before = looks(extension);
        const behind = chrome.open(LECTURE, { active: false });
        chrome.names(behind, "Lecture 1");
        chrome.go(behind, NEXT);
        await extension.passes(5 * SECOND);
        expect([said(extension).length, looks(extension) - before]).toEqual([1, 0]);
    });

    it("the same page loads once more", async () => {
        const { extension, chrome, letter } = await writing();
        chrome.reload(letter);
        await extension.passes(5 * SECOND);
        expect(said(extension)).toHaveLength(1);
    });
});

it("is not said any more from the moment on at which Cortex is paused, however long the disk takes to write that down", async () => {
    const { extension, chrome } = await writing();
    chrome.around = async (call, work, args) => {
        if (call === "storage.local.set" && JSON.stringify(args).includes('"day"')) await new Promise((resolve) => { setTimeout(resolve, 6 * SECOND); });
        return work();
    };
    // The day before it is still being written.
    await extension.says("DAY_VIEW", { ...day("two Macs", 2), detail: "Another minute." });
    await extension.says("DAY_VIEW", day("paused", 3));
    for (const title of ["Bank", "Clinic", "Letter"]) {
        chrome.open(`https://${title.toLowerCase()}.test/`).title = title;
        await extension.passes(1.5 * SECOND);
    }
    expect(said(extension)).toHaveLength(1);
    await extension.passes(20 * SECOND);
    expect((await extension.day())?.quieted).toMatchObject({ kind: "pause" });
});

it("is said once a second at most, and the last of it always", async () => {
    const { extension, chrome } = await writing();
    for (let page = 1; page <= 20; page += 1) {
        chrome.open(`https://example.net/${page}`).title = `Page ${page}`;
        await extension.passes(100);
    }
    await extension.passes(5 * SECOND);
    const heard = said(extension).slice(1);
    expect(heard.length).toBeLessThanOrEqual(4);
    expect(heard.at(-1)).toBe("Page 20 (https://example.net)");
});

describe("a private window", () => {
    it("is nothing, whatever is in it", async () => {
        const { extension, chrome, letter } = await writing();
        const secret = chrome.window("https://secret.test/one", { incognito: true });
        await extension.passes(2 * SECOND);
        chrome.names(secret, "A secret");
        chrome.go(secret, "https://secret.test/two");
        chrome.open("https://secret.test/three");
        await extension.passes(2 * SECOND);
        expect(said(extension).slice(1)).toEqual(["nothing"]);
        chrome.look(letter);
        await extension.settles();
        expect(said(extension).at(-1)).toBe("A letter (https://example.org)");
        expect(JSON.stringify(extension.heard())).not.toContain("secret");
    });
});

it("is nothing as well if there is no window at all", async () => {
    const extension = new Extension();
    await extension.wakes();
    await extension.meets();
    expect(said(extension)).toEqual(["nothing"]);
});

it("is not said to be nothing only because somebody is dragging a tab", async () => {
    const { extension, chrome } = await writing();
    chrome.refuses("tabs.query", "Tabs cannot be queried right now (user may be dragging a tab).");
    chrome.open(LECTURE);
    await extension.passes(2 * SECOND);
    expect(said(extension)).toHaveLength(1);
    chrome.works();
    chrome.open(NEXT).title = "Lecture 2";
    await extension.settles();
    expect(said(extension).slice(1)).toEqual(["Lecture 2 (https://www.youtube.com)"]);
});

it("is what somebody has gone to last, although an earlier look takes longer", async () => {
    const { extension, chrome, letter } = await writing();
    takesLong(chrome);
    chrome.leaves();
    await extension.settles();
    chrome.look(letter);
    await extension.passes(10 * SECOND);
    expect(said(extension)).toHaveLength(1);
});

describe("while Cortex does not want to hear it", () => {
    it.each(["paused", "day ended"])("nobody even looks, and after that it hears what is in front then, although it is the same as before: %s", async (name) => {
        const { extension, chrome, letter } = await writing();
        await extension.says("DAY_VIEW", day(name, 2));
        const before = looks(extension);
        chrome.open(LECTURE);
        await extension.goes(letter, NEXT);
        await extension.passes(60 * SECOND);
        chrome.leaves();
        await extension.passes(2 * SECOND);
        expect([said(extension).length, looks(extension) - before]).toEqual([1, 0]);
        await extension.goes(letter, LETTER);
        letter.title = "A letter";
        chrome.look(letter);
        await extension.says("DAY_VIEW", day("two Macs", 3));
        expect(said(extension)).toEqual(["A letter (https://example.org)", "A letter (https://example.org)"]);
    });

    it("a look that has begun before ends without a word", async () => {
        const { extension, chrome } = await writing();
        takesLong(chrome);
        chrome.leaves();
        await extension.settles();
        await extension.says("DAY_VIEW", day("paused", 2));
        await extension.passes(10 * SECOND);
        expect(said(extension)).toHaveLength(1);
    });

    it("quiet is no pause", async () => {
        const { extension, chrome } = await writing();
        await extension.says("DAY_VIEW", day("quiet", 2));
        chrome.open(LECTURE).title = "Lecture 1";
        await extension.settles();
        expect(said(extension)).toHaveLength(2);
    });

    it("a day that nobody can read changes nothing, nor one from before", async () => {
        const { extension, chrome } = await writing();
        await extension.says("DAY_VIEW", { ...day("paused", 9), table: null });
        await extension.says("DAY_VIEW", day("paused", 0));
        chrome.open(LECTURE).title = "Lecture 1";
        await extension.settles();
        expect(said(extension)).toHaveLength(2);
    });

    it("nothing is said, and nothing waits, while the line is down. The next one begins with it", async () => {
        const { extension, chrome } = await writing();
        await extension.hangsUp();
        const before = looks(extension);
        chrome.open(LECTURE).title = "Lecture 1";
        await extension.passes(500);
        expect([said(extension).length, looks(extension) - before]).toEqual([1, 0]);
        // The snapshot still says that Cortex is there while it is being met again.
        await extension.meets({ day: day("two Macs", 1) });
        await extension.passes(SECOND);
        expect(said(extension).slice(1)).toEqual(["Lecture 1 (https://www.youtube.com)"]);
    });

    it("a worker that has slept says it once it has met Cortex again", async () => {
        const { extension } = await writing();
        await extension.naps({ day: day("two Macs", 1) });
        expect(said(extension)).toEqual(["A letter (https://example.org)", "A letter (https://example.org)"]);
    });
});

it("is said once more after everything was erased, for Cortex has forgotten it as well", async () => {
    const { extension } = await writing();
    await extension.says("FORGET_EVERYTHING", {}, { correlation_id: "ask_1" });
    expect(said(extension)).toHaveLength(1);
    await extension.says("DAY_VIEW", day("nothing yet", 2));
    expect(said(extension)).toHaveLength(2);
});
