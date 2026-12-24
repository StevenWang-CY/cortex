import { afterEach, describe, expect, it, vi } from "vitest";
import { Site } from "../support/site";

/** What of a problem's page the script looks at, and much that it must not mistake for a verdict. */
const PAGE = `
    <div class="text-title-large"><a href="/problems/two-sum/">1. Two Sum</a></div>
    <a href="/tag/array/">Array</a><a href="/tag/hash-table/">Hash Table</a>
    <div class="acceptance">Accepted 9.2M / 18M</div>
    <div class="monaco-editor"><textarea></textarea><div class="view-lines"><div class="view-line">class Solution: secret</div></div></div>
    <button data-e2e-locator="console-run-button">Run</button><button data-e2e-locator="console-submit-button">Submit</button>
    <div id="results"></div><div id="history"></div>`;

let site: Site;
async function problem(name = "two-sum", content = PAGE): Promise<void> {
    site = new Site(`https://leetcode.com/problems/${name}/`, content);
    await site.run("leetcode");
}
afterEach(() => { site.close(); });

const latest = () => {
    const last = site.reports.at(-1);
    if (last?.type !== "problem") throw new Error("nothing was said");
    return last;
};
const put = (where: string, text: string, how = "data-cy='submission-result'") => {
    const place = document.getElementById(where);
    if (place) place.innerHTML = text ? `<span ${how}>${text}</span>` : "";
};
const presses = (label: string) => { [...document.querySelectorAll("button")].find(({ textContent }) => textContent === label)?.click(); };
/** Submit, and wait for the judge. */
async function submits(verdict: string, seconds = 3): Promise<void> {
    presses("Submit");
    put("results", "");
    site.passes(seconds * 1_000);
    put("results", verdict);
    site.passes(1_000);
}

describe("a problem", () => {
    it("is told every ten seconds, by its name, and by nothing that is in the editor", async () => {
        await problem();
        site.passes(9_000);
        expect(site.reports).toEqual([]);
        site.passes(1_000);
        expect(site.reports).toMatchObject([{ type: "problem", problem: { id: "two-sum", title: "1. Two Sum", tags: ["Array", "Hash Table"], wrong: 0, last: null, accepted: false }, seconds: 10 }]);
        site.passes(20_000);
        expect([site.reports.length, latest().seconds]).toEqual([3, 30]);
        expect(JSON.stringify(site.reports)).not.toMatch(/Solution|secret/);
    });

    it("begins anew as long as Cortex does not take it: what was submitted meanwhile does not count", async () => {
        await problem();
        await submits("Wrong Answer");
        await site.settles();
        site.chrome.answers = () => false;
        await submits("Wrong Answer");
        await site.settles();
        await submits("Accepted");
        await site.settles();
        site.chrome.answers = () => true;
        await submits("Runtime Error");
        expect(latest()).toMatchObject({ problem: { wrong: 1, last: "Runtime Error", accepted: false } });
        expect(latest().seconds).toBeLessThan(10);
        expect(vi.getTimerCount()).toBe(1);
    });

    it("is left when the page is another one", async () => {
        await problem();
        site.passes(10_000);
        site.goes("https://leetcode.com/explore/");
        site.passes(60_000);
        expect([site.reports.length, vi.getTimerCount()]).toEqual([1, 0]);
    });

    it("is the same one while only the part of its page changes", async () => {
        await problem();
        await submits("Wrong Answer");
        site.goes("https://leetcode.com/problems/two-sum/submissions/12345/");
        site.passes(10_000);
        expect(latest()).toMatchObject({ problem: { id: "two-sum", wrong: 1 } });
    });
});

describe("the clock", () => {
    it("is one, however many problems are opened", async () => {
        await problem();
        for (let count = 1; count <= 10; count += 1) {
            site.goes(`https://leetcode.com/problems/problem-${count}/`);
            site.passes(10_000);
        }
        expect(vi.getTimerCount()).toBe(1);
        expect(new Set(site.reports.map((report) => report.type === "problem" && report.problem.id)).size).toBe(10);
        // Nobody says more after ten problems than after one.
        const before = site.reports.length;
        site.passes(60_000);
        expect(site.reports.length - before).toBe(6);
    });

    it("stands still while nobody looks", async () => {
        await problem();
        site.hide();
        expect(vi.getTimerCount()).toBe(0);
        site.passes(600_000);
        expect(site.reports).toEqual([]);
        site.show();
        site.passes(10_000);
        expect(site.reports).toMatchObject([{ seconds: 10 }]);
    });

    it("ends with the extension, also while something is being judged", async () => {
        await problem();
        presses("Submit");
        site.leftAlone();
        site.passes(60_000);
        expect([site.reports, vi.getTimerCount()]).toEqual([[], 0]);
        site.goes("https://leetcode.com/problems/three-sum/");
        site.passes(60_000);
        expect([site.reports, vi.getTimerCount()]).toEqual([[], 0]);
    });
});

describe("what was submitted", () => {
    it("counts each time, also with the same verdict as before", async () => {
        await problem();
        await submits("Wrong Answer");
        expect(latest().problem).toMatchObject({ wrong: 1, last: "Wrong Answer", accepted: false });
        await submits("Wrong Answer");
        expect(latest().problem).toMatchObject({ wrong: 2 });
        await submits("Accepted 63 / 63 testcases passed");
        expect(latest().problem).toMatchObject({ wrong: 2, last: "Accepted", accepted: true });
        site.passes(60_000);
        expect(latest().problem).toMatchObject({ wrong: 2, accepted: true });
        // The time a judge takes is looked at closely, and no other.
        expect(vi.getTimerCount()).toBe(1);
    });

    it.each([["Wrong Answer", 1], ["Runtime Error", 1], ["Time Limit Exceeded", 1], ["Memory Limit Exceeded", 1], ["Compile Error", 0]])("knows a %s", async (text, wrong) => {
        await problem();
        await submits(text);
        expect(latest().problem).toMatchObject({ last: text, wrong });
    });

    it("counts one that wrote too much as well, although Cortex has no word for it", async () => {
        await problem();
        await submits("Output Limit Exceeded");
        expect(latest().problem).toMatchObject({ last: null, wrong: 1 });
    });

    /** Somebody has the keyboard in one of these, and hits these keys there. */
    const types = (where: string, key: string, more: KeyboardEventInit = {}) => {
        const field = document.querySelector(where) ?? document.body;
        // The editor on the page keeps its keys to itself.
        field.addEventListener("keydown", (event) => { event.stopImmediatePropagation(); }, { once: true });
        field.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...more }));
    };
    const judged = (verdict: string) => {
        site.passes(3_000);
        put("results", verdict);
        site.passes(10_000);
        return latest().problem.wrong;
    };

    it.each<[string, string, string, KeyboardEventInit]>([
        ["Command", "the editor", ".monaco-editor textarea", { metaKey: true }], ["Control", "the editor", ".monaco-editor textarea", { ctrlKey: true }],
        ["Command", "the page", "body", { metaKey: true }],
    ])("counts as well if it was submitted with %s and Return, in %s", async (_, __, where, keys) => {
        await problem();
        types(where, "Enter", keys);
        expect(judged("Wrong Answer")).toBe(1);
    });

    it.each<[string, string, string, KeyboardEventInit]>([
        ["Return alone", ".monaco-editor textarea", "Enter", {}], ["another key", ".monaco-editor textarea", "'", { metaKey: true }],
        ["Return in a comment on the page", "#comment", "Enter", { metaKey: true }],
    ])("counts nothing after %s", async (_, where, key, keys) => {
        await problem("two-sum", `${PAGE}<textarea id="comment"></textarea>`);
        types(where, key, keys);
        expect(judged("Wrong Answer")).toBe(0);
    });

    it("counts nothing that nobody has submitted: earlier submissions, a test run, or how many others were accepted", async () => {
        await problem();
        for (let look = 0; look < 3; look += 1) {
            put("history", '<div class="submission">Wrong Answer</div><div class="submission">Runtime Error</div>', "class='status'");
            site.passes(5_000);
            put("history", "");
            site.passes(5_000);
        }
        presses("Run");
        put("results", "Wrong Answer");
        site.passes(10_000);
        expect(latest().problem).toMatchObject({ wrong: 0, last: null, accepted: false });
    });

    it("does not take the verdict on an earlier submission for the one on this one", async () => {
        await problem();
        put("results", "Wrong Answer");
        presses("Submit");
        site.passes(4_000);
        expect(site.reports).toEqual([]);
        put("results", "Accepted");
        site.passes(1_000);
        expect(site.reports.map((report) => report.type === "problem" && report.problem)).toMatchObject([{ wrong: 0, last: "Accepted" }]);
    });

    it("does not take a text in which such words turn up for a verdict", async () => {
        await problem();
        presses("Submit");
        put("history", `Why do I get a wrong answer here? ${"I have tried it with a table as well. ".repeat(6)}`, "class='submission'");
        site.passes(10_000);
        expect(latest().problem).toMatchObject({ wrong: 0, last: null });
    });

    it("waits two minutes for a verdict, and then for none", async () => {
        await problem();
        presses("Submit");
        site.passes(121_000);
        expect(vi.getTimerCount()).toBe(1);
        put("results", "Wrong Answer");
        site.passes(10_000);
        expect(latest().problem).toMatchObject({ wrong: 0, last: null });
    });

    it("is heard also after the page has made itself another button", async () => {
        await problem();
        const button = document.querySelector("[data-e2e-locator='console-submit-button']");
        button?.replaceWith(button.cloneNode(true));
        site.passes(10_000);
        await submits("Wrong Answer");
        expect(latest().problem).toMatchObject({ wrong: 1 });
    });

    it("begins anew with another problem, and is not mistaken for that", async () => {
        await problem();
        await submits("Wrong Answer");
        presses("Submit");
        site.goes("https://leetcode.com/problems/three-sum/");
        put("results", "Runtime Error");
        site.passes(10_000);
        expect(latest().problem).toMatchObject({ id: "three-sum", wrong: 0, last: null });
    });
});

it("listens to nothing on the page but the press on that one button, and the keys that do the same", async () => {
    const heard: string[] = [];
    site = new Site("https://leetcode.com/problems/two-sum/", PAGE);
    vi.spyOn(EventTarget.prototype, "addEventListener").mockImplementation(function add(this: EventTarget, type: string) {
        heard.push(`${this instanceof Element ? this.textContent : "navigation"}: ${type}`);
    });
    await site.run("leetcode");
    // It looks for that button again and again, for the page may have made itself another one.
    site.passes(60_000);
    expect(heard.sort()).toEqual(["Submit: click", "navigation: currententrychange"]);
    expect([...site.listened].sort()).toEqual(["document: visibilitychange", "window: keydown", "window: pagehide", "window: pageshow"]);
});

it("does nothing in a private window", async () => {
    site = new Site("https://leetcode.com/problems/two-sum/", PAGE);
    site.chrome.seen.extension.inIncognitoContext = true;
    await site.run("leetcode");
    site.passes(60_000);
    expect([site.reports, vi.getTimerCount()]).toEqual([[], 0]);
});
