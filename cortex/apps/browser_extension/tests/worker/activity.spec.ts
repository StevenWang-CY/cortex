/** What this browser tells Cortex about what somebody is at, and what it leaves out. */
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Reading, Report } from "../../between/messages";
import { cleanAddress, cleanTitle, isPrivate, titleOf } from "../../worker/activity/clean";
import { kindOf } from "../../worker/activity/kinds";
import { readProblem } from "../../worker/activity/problem";
import { wordsFor } from "../../worker/activity/readings";
import { digestOf } from "../../worker/address";
import type { Tab } from "../support/chrome";
import { dayNamed } from "../support/documents";
import { Extension } from "../support/extension";

afterEach(() => { vi.useRealTimers(); });

/** Made here, so that nobody who looks for lost keys finds one in this file. */
const letters = (count: number) => "aB3".repeat(count).slice(0, count);
const SECRET = `${letters(6)}9${letters(5)}`;

describe("a title", () => {
    it.each([
        ["Time, Clocks", "Time, Clocks"],
        ["  a\n\tb\u0000c  ", "a b c"],
        // Text that would be read backwards, and letters without width.
        ["safe\u202Efdp.exe", "safefdp.exe"], ["a\u200Bb", "ab"],
        ["把分布式系统那一章写完", "把分布式系统那一章写完"],
        ["ｆｕｌｌ　ｗｉｄｔｈ", "ｆｕｌｌ ｗｉｄｔｈ"],
        [undefined, ""], [7, ""],
    ])("is cleaned: %j", (title, clean) => { expect(cleanTitle(title)).toBe(clean); });

    it.each([
        `sk-${letters(30)}`, `sk-ant-${letters(30)}`, `AKIA${"A1".repeat(8)}`, `ghp_${letters(36)}`, `github_pat_${letters(40)}`,
        `xoxb-${"1".repeat(12)}`, `eyJ${letters(20)}.${letters(20)}.${letters(20)}`,
    ])("does not carry a key: %s", (key) => { expect(cleanTitle(`before ${key} after`)).toBe("before … after"); });

    it.each([
        [`Config: password=${SECRET}`, "Config: password=…"],
        [`password: "${SECRET}"`, 'password: "…"'],
        [`API_KEY = ${SECRET}`, "API_KEY = …"], [`api_key: ${SECRET}`, "api_key: …"], [`client-secret=${SECRET}`, "client-secret=…"],
        [`Authorization: Bearer ${SECRET}`, "Authorization: Bearer …"], [`Bearer ${SECRET}`, "Bearer …"],
        [`ｐａｓｓｗｏｒｄ=${SECRET}`, "password=…"],
        [`-----BEGIN RSA PRIVATE KEY----- ${letters(40)}`, "…"],
        [`https://alice:${SECRET}@db.example.org/x`, "https://db.example.org/x"], [`postgres://alice:${SECRET}@db/x`, "postgres://db/x"],
        ["/Users/alice/Documents/tax-2026.pdf", "…/tax-2026.pdf"], ["Editing ~/work/plan.md", "Editing …/plan.md"], ["C:\\Users\\alice\\plan.docx", "…/plan.docx"],
        ["\\\\server\\share\\plan.docx", "…/plan.docx"], ["file (/home/alice/a.txt)", "file (…/a.txt)"],
    ])("does not carry %s", (title, clean) => { expect(cleanTitle(title)).toBe(clean); });

    it.each([
        "How to reset your password", "Password managers compared", "What is a bearer token?", "The secret garden", "Token ring networks", "Authorization in Django",
        "API key rotation guide", "secret: the story of a spy", "and/or", "24/7 support", "TCP/IP", "/r/programming", "Users/groups in Linux",
    ])("may be about such things: %s", (title) => { expect(cleanTitle(title)).toBe(title); });

    it("has an end", () => { expect(cleanTitle("a".repeat(10_000))).toHaveLength(160); });

    it.each([
        ["https://example.org/a?token=1", "example.org/a?token=1"], ["http://localhost:8080/", "localhost:8080"],
        ["https://www.example.org/a%20b", "example.org/a b"], ["https://xn--bcher-kva.example/pfad?q=1", "bücher.example/pfad?q=1"],
        ["file:///Users/somebody/secret.txt", "file:///Users/somebody/secret.txt"], ["https://example.org/%zz?a", "example.org/%zz?a"],
    ])("is none if it is only the address: %s", (url, title) => { expect(titleOf({ url, title })).toBe(""); });

    it.each([
        ["https://example.org/a", "A page"], ["https://example.org/", "/"], ["https://example.org/pubs/clocks.pdf", "clocks.pdf"], ["https://example.org/1", "1"],
    ])("is one if it only looks a little like it: %s", (url, title) => { expect(titleOf({ url, title })).toBe(title); });
});

describe("an address that is passed on", () => {
    it.each([
        ["https://www.youtube.com/watch?v=abc&list=x&si=tracker&t=20s", "https://www.youtube.com/watch?v=abc&list=x&t=20s"],
        ["https://me:secret@example.org/a", "https://example.org/a"],
        ["https://example.org/a?session=1#access_token=2", "https://example.org/a"],
        ["https://docs.google.com/presentation/d/1/edit#slide=id.p7", "https://docs.google.com/presentation/d/1/edit#slide=id.p7"],
        [`https://example.org/?id=${"a".repeat(101)}`, "https://example.org/"], [`https://example.org/?id=ghp_${letters(36)}`, "https://example.org/"],
        ["file:///etc/passwd", null], ["chrome://settings/", null], ["javascript:alert(1)", null], [undefined, null],
        [`https://example.org/${"a".repeat(3_000)}`, null],
    ])("%s", (address, clean) => { expect(cleanAddress(address)).toBe(clean); });

    it.each([
        "https://mail.google.com/mail/u/0/", "https://www.paypal.com/", "https://online.bankofamerica.com/", "https://mychart.example.org/", "https://www.irs.gov/",
        "https://accounts.google.com/", "https://example.org/login?next=/", "https://example.org/reset/abc", "https://github.com/settings/billing/", "https://www.google.com/search?q=x",
        "http://localhost:3000/", "http://192.168.1.4/", "http://10.0.0.8/", "http://printer.local/", "http://127.0.0.1:9472/", "http://[::1]/", "chrome://history/", "file:///a",
        "https://example.org/reset-password/abcdef", "https://example.org/magic-link/abcdef", "https://example.org/users/verify_email?code=1", "https://example.org/account/recovery",
        "https://example.org/invite/abcdef", "https://example.org/oauth2/callback", "https://example.org/auth", "https://hooks.slack.com/services/T0/B0/x",
        "https://www.hsbc.com.hk/", "https://www.barclays.co.uk/", "https://cash.app/x", "https://vault.bitwarden.com/", "https://www.gov.uk/", "https://mail.proton.me/", "http://build.corp/",
    ])("is not passed on at all: %s", (address) => { expect(isPrivate(address)).toBe(true); });

    it.each([
        "https://docs.python.org/3/library/stdtypes.html", "https://lamport.azurewebsites.net/pubs/time-clocks.pdf", "https://stackoverflow.com/questions/1",
        "https://scholar.google.com/scholar?q=x", "https://thebankofideas.org/", "https://example.org/blog/how-to-login-users", "https://example.org/authors/ann",
        "https://example.org/verified-science", "https://example.org/docs/passwordless", "https://www.cam.ac.uk/research", "https://healthline.example/x",
    ])("may be passed on: %s", (address) => { expect(isPrivate(address)).toBe(false); });
});

describe("what kind of page it is", () => {
    it.each([
        ["https://docs.python.org/3/", "documentation"], ["https://arxiv.org/pdf/2401.1.pdf", "documentation"], ["https://react.dev/learn", "documentation"], ["https://example.org/docs/a", "documentation"],
        ["https://arxiv.org/abs/2401.1", "educational"], ["https://stackoverflow.com/questions/1", "educational"], ["https://leetcode.com/problems/two-sum/", "educational"], ["https://www.coursera.org/learn/x", "educational"],
        ["https://en.wikipedia.org/wiki/X", "reference"], ["https://www.google.com/search?q=x", "reference"], ["https://www.google.de/search?q=x", "reference"],
        ["https://github.com/a/b", "code_host"], ["https://claude.ai/chat/1", "ai_assistant"], ["https://www.youtube.com/watch?v=1", "video"],
        ["https://x.com/a", "social"], ["https://app.slack.com/client/1", "social"], ["https://www.netflix.com/", "entertainment"],
        ["https://example.org/", "other"], ["https://notgithub.com/", "other"], ["chrome://newtab/", "other"], [undefined, "other"],
    ])("%s: %s", (address, kind) => { expect(kindOf(address)).toBe(kind); });

    it("goes by what somebody has said of the site, and by the list if they have said nothing", () => {
        const kinds = (address: string) => [true, null, false].map((draws) => kindOf(address, draws));
        expect(kinds("https://example.org/")).toEqual(["entertainment", "other", "other"]);
        expect(kinds("https://www.youtube.com/watch?v=1")).toEqual(["entertainment", "video", "other"]);
        // That they let a site through says nothing about what it is good for.
        expect(kinds("https://github.com/a/b")).toEqual(["entertainment", "code_host", "code_host"]);
        expect(kinds("chrome://newtab/")).toEqual(["other", "other", "other"]);
    });
});

/** Cortex asks a question, and gets this answer. */
async function answer(extension: Extension, question: "CONTEXT_REQUEST" | "WORKSPACE_REPORT"): Promise<Record<string, unknown>> {
    await extension.says(question, {}, { correlation_id: "question-1" });
    // What is in front is said when it changes, whatever else is said at that moment.
    const said = extension.line.sent.filter(({ type }) => type !== "IN_FRONT").at(-1);
    expect(said).toMatchObject({ type: question === "CONTEXT_REQUEST" ? "CONTEXT_RESPONSE" : question, correlation_id: "question-1" });
    return said?.payload ?? {};
}

describe("what Cortex hears about the open tabs", () => {
    interface Context { readonly active_tab_title: string; readonly active_tab_url: string; readonly all_tabs: readonly object[] }
    const context = async (extension: Extension) => (await answer(extension, "CONTEXT_REQUEST")).browser_context as Context;

    async function browser(): Promise<Extension> {
        const extension = new Extension();
        await extension.wakes();
        await extension.meets();
        return extension;
    }

    it("is their titles, their sites and what one would need to find them again", async () => {
        const extension = await browser(), { chrome } = extension;
        chrome.window("https://docs.python.org/3/library/stdtypes.html?token=1").title = "Built-in Types";
        await extension.passes(90_000);
        const front = chrome.open("https://www.youtube.com/watch?v=abc");
        front.title = "Lecture 4 - YouTube";
        const said = await context(extension);
        expect(said).toMatchObject({ active_tab_title: "Lecture 4 - YouTube", active_tab_url: "https://www.youtube.com" });
        expect(said.all_tabs).toMatchObject([
            { title: "Built-in Types", url: "https://docs.python.org", tab_type: "documentation", is_active: false, last_activated_ago_seconds: 90 },
            { title: "Lecture 4 - YouTube", url: "https://www.youtube.com", tab_type: "video", is_active: true, tab_id: front.id, page: await digestOf("https://www.youtube.com/watch?v=abc") },
        ]);
    });

    it("holds no address beyond its site, not even where Chrome uses it as a title", async () => {
        const extension = await browser();
        extension.chrome.window("https://example.org/inbox/42?token=abc#part");
        expect(JSON.stringify(await context(extension))).not.toMatch(/inbox|token|part/);
    });

    it("is nothing about private windows", async () => {
        const extension = await browser(), { chrome } = extension;
        chrome.window("https://example.org/").title = "Mine";
        chrome.window("https://example.net/", { incognito: true }).title = "Private";
        const said = await context(extension);
        expect(said).toMatchObject({ active_tab_title: "", active_tab_url: "" });
        expect(said.all_tabs).toHaveLength(1);
        expect(JSON.stringify(said)).not.toMatch(/Private|example\.net/);
    });

    it.each([
        ["https://mail.google.com/mail/u/0/#inbox", "Your test results from Dr. Weiss - somebody@example.org - Gmail"], ["https://www.paypal.com/myaccount/summary", "PayPal: balance 1.204,11 EUR"],
        ["https://mychart.example.org/visits", "MyChart - Oncology appointment, 7 January"], ["https://example.org/account/recovery", "Your code is 482913"],
    ])("is of letters, money, health and passwords only that such a page is there: %s", async (address, title) => {
        const extension = await browser(), { chrome } = extension;
        chrome.window("https://example.org/").title = "Something else";
        const tab = chrome.open(address);
        tab.title = title;
        const said = await context(extension);
        // So that Cortex knows it for the same page as long as it is one.
        expect(said.all_tabs[1]).toMatchObject({ tab_id: tab.id, title: "", url: "", tab_type: "other", is_active: true, page: await digestOf(address) });
        expect(said).toMatchObject({ active_tab_title: "", active_tab_url: "" });
        await extension.says("DAY_VIEW", dayNamed("two Macs"));
        await extension.passes(2_000);
        expect(extension.heard("IN_FRONT").at(-1)?.payload).toMatchObject({ tab: { tab_id: tab.id, title: "", url: "" } });
        expect(JSON.stringify(extension.heard())).not.toContain(title);
    });

    it("goes by what they have said of a site for when they stay on something, also for another worker", async () => {
        const extension = await browser(), { chrome } = extension;
        const kinds = async () => (await context(extension)).all_tabs.map((tab) => (tab as { readonly tab_type: string }).tab_type);
        for (const address of ["https://www.zhihu.com/question/1", "https://www.reddit.com/r/a", "https://mail.google.com/mail/"]) chrome.window(address);
        expect(await kinds()).toEqual(["other", "social", "other"]);
        for (const address of ["zhihu.com", "mail.google.com"]) await extension.press({ type: "another site", address });
        await extension.press({ type: "site", name: "Reddit", waits: false });
        await extension.naps();
        // Of letters nobody says more than that they are there, whatever else is said about them.
        expect(await kinds()).toEqual(["entertainment", "other", "other"]);
        await extension.press({ type: "site", name: "zhihu.com", waits: false });
        await extension.press({ type: "site", name: "Reddit", waits: true });
        expect(await kinds()).toEqual(["other", "social", "other"]);
    });

    it("goes by the list if nobody can read what they have said", async () => {
        const extension = await browser();
        extension.chrome.window("https://www.reddit.com/r/a");
        await extension.press({ type: "site", name: "Reddit", waits: false });
        extension.chrome.refuses("storage.local.get", "IO error", ([keys]) => JSON.stringify(keys).includes("let_through"));
        await extension.naps();
        expect((await context(extension)).all_tabs).toMatchObject([{ tab_type: "social" }]);
    });

    it("is not what was looked for, unless the title says so", async () => {
        const extension = await browser();
        extension.chrome.window("https://www.google.com/search?q=split+a+string");
        expect((await context(extension)).all_tabs).toMatchObject([{ url: "https://www.google.com" }]);
        expect(JSON.stringify(await context(extension))).not.toMatch(/split/);
    });

    it("is never older than now, also if the clock was set back since", async () => {
        const extension = await browser();
        extension.chrome.window("https://example.org/").lastAccessed = Date.now() + 60_000;
        expect((await context(extension)).all_tabs).toMatchObject([{ last_activated_ago_seconds: 0 }]);
    });

    it("is an answer also if the browser cannot tell", async () => {
        const extension = await browser();
        extension.chrome.refuses("tabs.query", "no window");
        expect(await answer(extension, "CONTEXT_REQUEST")).toEqual({});
        expect(await answer(extension, "WORKSPACE_REPORT")).toEqual({});
    });
});

const LECTURE = "https://www.youtube.com/watch?v=abc";
/** Of a visit that has just begun, unless it is said otherwise. */
const reading = (change: Partial<Reading> = {}): Reading => ({
    site: "youtube", what: "video", title: "Lecture 4", url: LECTURE, place: { kind: "video", at: 600, of: 3_600 }, seconds: 300, since: Date.now(), ...change,
});
type Told = Readonly<Record<string, unknown>>;
/** What Cortex was told the last time about the pages somebody was on. */
const told = (extension: Extension) => (extension.heard("ACTIVITY_SYNC").at(-1)?.payload.activities ?? []) as readonly Told[];

describe("how far somebody is", () => {
    /** A page that reports is a page that is open. */
    async function reader(address = LECTURE) {
        const extension = await Extension.up();
        const tab = extension.chrome.open(address), since = Date.now();
        await extension.settles();
        const take = async (one: Partial<Reading> = {}, from: Tab = tab) => extension.reports({ type: "reading", reading: reading({ since, ...one }) }, from);
        /** Everything that is known, whatever was told lately. */
        const known = async () => {
            await extension.naps();
            return told(extension);
        };
        return { extension, tab, take, known };
    }

    it("is told in the words of a line that ends with it", () => {
        expect([
            wordsFor({ kind: "video", at: 1_860, of: 3_600 }), wordsFor({ kind: "video", at: 0, of: 5_400 }), wordsFor({ kind: "video", at: 3_580, of: 3_600 }),
            wordsFor({ kind: "scroll", percent: 41.6 }), wordsFor({ kind: "cell", at: 3, of: 20 }), wordsFor({ kind: "open" }),
        ]).toEqual(["29 min left", "1 h 30 left", "nearly over", "42% read", "cell 3 of 20", ""]);
    });

    it("leads back to the very second", async () => {
        const { take, known } = await reader();
        await take();
        expect(await known()).toEqual([{
            content_id: "https://youtube.com/watch?v=abc", platform: "youtube", content_type: "video", title: "Lecture 4",
            url: `${LECTURE}&t=600`, position_description: "50 min left", duration_spent_s: 300, last_visited: Date.now(), completion_pct: 17,
        }]);
    });

    it("is told when Cortex comes, and then once a minute at most, however many pages report", async () => {
        const { extension, take } = await reader();
        const count = () => extension.heard("ACTIVITY_SYNC").length;
        expect(count()).toBe(1);
        for (let second = 0; second < 59; second += 1) {
            await take({ place: { kind: "video", at: 600 + second, of: 3_600 } });
            await extension.passes(1_000);
        }
        expect(count()).toBe(1);
        await extension.passes(1_000);
        await take({ place: { kind: "video", at: 700, of: 3_600 } });
        await take({ place: { kind: "video", at: 701, of: 3_600 } });
        expect(count()).toBe(2);
        expect(told(extension)).toMatchObject([{ position_description: "48 min left" }]);
    });

    it("is written down when something is new about it, and else now and then", async () => {
        const { extension, take } = await reader("https://www.hackerrank.com/challenges/x/problem");
        const { writes } = extension.chrome.local;
        const solving = (seconds: number, change: Partial<Reading> = {}) => take({ what: "code_problem", url: "https://www.hackerrank.com/challenges/x/problem", place: { kind: "open" }, seconds, ...change });
        writes.length = 0;
        for (let second = 0; second < 60; second += 1) { await extension.passes(1_000); await solving(second); }
        expect(writes).toHaveLength(4);
        await solving(60, { done: true });
        await solving(60, { done: true });
        expect(writes).toHaveLength(5);
        await solving(1, { since: Date.now() });
        expect(writes).toHaveLength(6);
    });

    it("adds up over visits, and counts one visit once", async () => {
        const { extension, take, known } = await reader();
        await take({ seconds: 60 });
        await extension.passes(15_000);
        await take({ seconds: 120 });
        const since = Date.now();
        await take({ since, seconds: 30 });
        await take({ since, seconds: 45, place: { kind: "video", at: 10, of: 3_600 } });
        expect(await known()).toMatchObject([{ duration_spent_s: 165, completion_pct: 17 }]);
    });

    it("keeps the title when a page is asked before it has one", async () => {
        const { extension, take, known } = await reader();
        await take();
        await extension.passes(15_000);
        await take({ since: Date.now(), title: "" });
        expect(await known()).toMatchObject([{ title: "Lecture 4" }]);
    });

    it("keeps nothing of an address that is not needed to open the page", async () => {
        const { extension, take, known } = await reader();
        await take({ url: `${LECTURE}&session=${SECRET}#access_token=${SECRET}` });
        expect(await known()).toMatchObject([{ url: `${LECTURE}&t=600` }]);
        expect(JSON.stringify(await extension.chrome.local.get(null))).not.toContain(SECRET);
    });

    it("is one page however it was reached", async () => {
        const { take, known } = await reader();
        await take();
        await take({ url: `${LECTURE}&feature=share` });
        await take({ url: "https://www.youtube.com/watch?v=other" });
        expect((await known()).map(({ content_id }) => content_id).sort()).toEqual(["https://youtube.com/watch?v=abc", "https://youtube.com/watch?v=other"]);
    });

    it("is kept, and forgotten after ninety days", async () => {
        const { extension, take, known } = await reader();
        await take();
        await extension.sleepsFor(89 * 86_400_000);
        await extension.meets();
        expect(told(extension)).toHaveLength(1);
        await take({ url: "https://www.youtube.com/watch?v=new", since: Date.now() });
        await extension.sleepsFor(86_400_000);
        // Whether or not somebody learns anything new meanwhile.
        await extension.meets();
        expect(told(extension).map(({ content_id }) => content_id)).toEqual(["https://youtube.com/watch?v=new"]);
        expect(JSON.stringify(await extension.chrome.local.get("readings"))).not.toContain("abc");
        expect(await known()).toHaveLength(1);
    });

    it("is forgotten after ninety days also where Cortex never comes again", async () => {
        const { extension, take } = await reader();
        await take();
        await extension.sleepsFor(90 * 86_400_000);
        extension.chrome.startup.happens();
        await extension.settles();
        expect(await extension.chrome.local.get("readings")).toEqual({ readings: {} });
    });

    it("is kept for two hundred pages, and told of ten", async () => {
        const { extension, take, known } = await reader();
        for (let page = 0; page < 205; page += 1) {
            vi.setSystemTime(Date.now() + 1);
            await take({ url: `https://www.youtube.com/watch?v=${page}` });
        }
        const { readings: kept } = await extension.chrome.local.get("readings");
        expect(Object.keys(kept as object)).toHaveLength(200);
        const said = await known();
        expect([said.length, said[0]?.content_id]).toEqual([10, "https://youtube.com/watch?v=204"]);
    });

    it("is not believed only because a page says so", async () => {
        const { extension, tab, take, known } = await reader();
        for (const one of [
            null, "x", {}, reading({ url: "javascript:alert(1)" }), reading({ url: "chrome://settings/" }), reading({ what: "malware" as never }),
            reading({ place: { kind: "nowhere" } as never }), reading({ place: null as never }),
        ]) await extension.reports({ type: "reading", reading: one as Reading }, tab);
        expect(await known()).toEqual([]);
        await take({ seconds: Infinity, place: { kind: "video", at: -5, of: 1e12 }, title: "a\u202Eb" });
        expect(await known()).toMatchObject([{ title: "ab", duration_spent_s: 0, completion_pct: 0 }]);
    });

    it("is not believed from a page of another site", async () => {
        const { extension, take, known } = await reader();
        const docs = extension.chrome.open("https://developer.mozilla.org/en-US/docs/Web");
        await take({ url: "https://evil.test/login-to-continue" }, docs);
        await take({}, docs);
        await take({ url: "https://m.youtube.com/watch?v=abc" });
        expect(await known()).toEqual([]);
        await take({ url: "https://developer.mozilla.org/en-US/docs/Web/API", what: "article", place: { kind: "scroll", percent: 30 } }, docs);
        expect(await known()).toMatchObject([{ url: "https://developer.mozilla.org/en-US/docs/Web/API" }]);
    });

    it("is not heard from a private window", async () => {
        const { extension, take, known } = await reader();
        const secret = extension.chrome.window(LECTURE, { incognito: true });
        expect(await take({}, secret)).toBe(false);
        expect(await known()).toEqual([]);
    });

    it("is still known after the disk was full, or could not be read once", async () => {
        const { extension, take, known } = await reader();
        for (let page = 0; page < 5; page += 1) await take({ url: `https://www.youtube.com/watch?v=${page}` });
        extension.chrome.diskIsFull();
        await take();
        extension.chrome.works();
        await take();
        expect(await known()).toHaveLength(6);
        await extension.sleeps();
        extension.chrome.refuses("storage.local.get", "the disk is busy", ([names]) => String(names) === "readings");
        await extension.wakes();
        await extension.meets();
        await take({ url: "https://www.youtube.com/watch?v=lost" });
        extension.chrome.works();
        await take({ url: "https://www.youtube.com/watch?v=next" });
        expect(await known()).toHaveLength(7);
    });
});

describe("while Cortex does not want to hear of it", () => {
    const PROBLEM = "https://leetcode.com/problems/two-sum/";
    const problem = { id: "two-sum", title: "1. Two Sum", tags: ["Array"], wrong: 2, last: "Wrong Answer", accepted: false } as const;
    const day = (name: string, rev: number) => ({ ...dayNamed(name), rev });

    /** Somebody has a lecture and a problem open, and their pages say how it goes. */
    async function working() {
        const extension = await Extension.up({ day: day("two Macs", 1) }), { chrome } = extension;
        const lecture = chrome.open(LECTURE), exercise = chrome.open(PROBLEM);
        await extension.settles();
        const says = async (since: number, seconds = 30) => [
            await extension.reports({ type: "reading", reading: reading({ since, seconds }) }, lecture),
            await extension.reports({ type: "problem", problem, seconds, since }, exercise),
        ];
        const heard = () => extension.heard().filter(({ type }) => type === "ACTIVITY_SYNC" || type === "LEETCODE_CONTEXT_UPDATE").length;
        const kept = async () => (await chrome.local.get("readings")).readings as Readonly<Record<string, { readonly seconds: number }>> | undefined;
        return { extension, says, heard, kept };
    }

    it.each<[string, (extension: Extension) => Promise<void>]>([
        ["it is paused", (extension) => extension.says("DAY_VIEW", day("paused", 2))],
        ["the day was ended", (extension) => extension.says("DAY_VIEW", { ...day("paused", 2), quieted: { kind: "day", title: "The day is over", detail: "", until: null } })],
        ["it is not there", (extension) => extension.hangsUp()],
    ])("because %s, nothing is taken, nothing is written down, and nothing is said", async (_, begins) => {
        const { extension, says, heard, kept } = await working(), since = Date.now();
        await extension.passes(1_000);
        await begins(extension);
        const { length } = extension.chrome.local.writes, before = heard();
        for (let time = 1; time <= 8; time += 1) {
            await extension.passes(15_000);
            expect(await says(since, 15 * time)).toEqual([false, false]);
            expect(await says(Date.now())).toEqual([false, false]);
        }
        expect([heard() - before, extension.chrome.local.writes.slice(length).filter((names) => names.includes("readings")), await kept()]).toEqual([0, [], undefined]);
    });

    it("a visit that was going on counts neither then nor afterwards, and one that begins afterwards does", async () => {
        const { extension, says, kept } = await working(), since = Date.now();
        expect(await says(since)).toEqual([true, true]);
        await extension.passes(1_000);
        await extension.says("DAY_VIEW", day("paused", 2));
        await extension.passes(60_000);
        await extension.says("DAY_VIEW", day("two Macs", 3));
        expect(await says(since, 100)).toEqual([false, false]);
        expect(Object.values(await kept() ?? {}).map(({ seconds }) => seconds)).toEqual([30, 30]);
        expect(await says(Date.now(), 10)).toEqual([true, true]);
        expect(Object.values(await kept() ?? {}).map(({ seconds }) => seconds)).toEqual([40, 40]);
    });

    it("a clock that was set back does not make them wait until it has caught up", async () => {
        const { says } = await working();
        vi.setSystemTime(Date.now() - 3_600_000);
        expect(await says(Date.now())).toEqual([true, true]);
    });
});

describe("what could be carried on with on another Mac", () => {
    interface Page { readonly url: string; readonly title: string; readonly detail: string; readonly seen: number }
    const pages = async (extension: Extension) => (await answer(extension, "WORKSPACE_REPORT")).pages as readonly Page[];
    const titles = async (extension: Extension) => (await pages(extension)).map(({ title }) => title);

    /** One page after another is opened and looked at, a second between them. */
    async function looked(...names: string[]): Promise<Extension> {
        const extension = new Extension();
        await extension.wakes();
        await extension.meets();
        for (const [index, name] of names.entries()) {
            await extension.passes(1_000);
            const url = `https://example.org/${name}`;
            (index === 0 ? extension.chrome.window(url) : extension.chrome.open(url)).title = name;
        }
        return extension;
    }

    it("is the page in front, and then the four that were looked at last", async () => {
        const extension = await looked("one", "two", "three", "four", "five", "six");
        await extension.passes(1_000);
        const [first] = extension.chrome.tabs;
        if (first) extension.chrome.look(first);
        expect(await titles(extension)).toEqual(["one", "six", "five", "four", "three"]);
    });

    it("begins with the page somebody is reading, whatever they have opened behind it, and those come last", async () => {
        const extension = await looked("earlier", "paper"), { chrome } = extension;
        const paper = chrome.front;
        for (const name of ["a", "b", "c", "d", "e", "f"]) {
            await extension.passes(60_000);
            chrome.open(`https://example.org/${name}`, { active: false, ...(paper ? { from: paper } : {}) }).title = name;
        }
        await extension.settles();
        expect(await titles(extension)).toEqual(["paper", "earlier", "f", "e", "d"]);
        // As soon as one of them is looked at, it is like any other.
        await extension.passes(60_000);
        const [, , a] = chrome.tabs;
        if (a) chrome.look(a);
        if (paper) chrome.look(paper);
        expect((await titles(extension)).slice(0, 3)).toEqual(["paper", "a", "earlier"]);
    });

    it("tells how far somebody is, and leaves out what they have finished", async () => {
        const extension = await looked("other"), { chrome } = extension;
        const lecture = chrome.open(LECTURE), docs = chrome.open("https://developer.mozilla.org/en-US/docs/Web");
        docs.title = "Web";
        await extension.reports({ type: "reading", reading: reading({ place: { kind: "video", at: 3_550, of: 3_600 } }) }, lecture);
        await extension.reports({ type: "reading", reading: reading({ url: "https://developer.mozilla.org/en-US/docs/Web", what: "article", place: { kind: "scroll", percent: 30 } }) }, docs);
        expect((await pages(extension)).map(({ title, detail }) => [title, detail])).toEqual([["Web", "30% read"], ["other", ""]]);
    });

    it("leaves out what is private or open twice, and every secret in an address", async () => {
        const extension = await looked(), { chrome } = extension;
        chrome.window("https://mail.google.com/mail/u/0/");
        chrome.open("http://localhost:3000/");
        chrome.open("https://example.org/reset-password/abcdef");
        chrome.open("https://example.org/a?session=secret").title = "A";
        chrome.open("https://example.org/a?session=other").title = "A";
        chrome.window("https://example.net/", { incognito: true });
        expect(await pages(extension)).toMatchObject([{ url: "https://example.org/a", title: "A", seen: Date.now() }]);
    });

    it("calls a page without a title by its file, or else by its site", async () => {
        const extension = await looked(), { chrome } = extension;
        chrome.window("https://example.org/pubs/time%20clocks.pdf");
        chrome.open("https://example.net/reports/");
        expect(await titles(extension)).toEqual(["example.net", "time clocks.pdf"]);
    });
});

describe("a problem somebody works on", () => {
    const PAGE = "https://leetcode.com/problems/two-sum/description/";
    const problem = { id: "two-sum", title: "1. Two Sum", tags: ["Array"], wrong: 2, last: "Wrong Answer", accepted: false } as const;
    const report = (change: object = {}, since = Date.now()): Report => ({ type: "problem", problem: { ...problem, ...change }, seconds: 90, since });

    it("is passed on at once, with what is needed and nothing else", async () => {
        const extension = await Extension.up();
        const tab = extension.chrome.open(PAGE);
        await extension.reports(report({ code: "def two_sum(): secret" }), tab);
        expect(extension.heard("LEETCODE_CONTEXT_UPDATE").map(({ payload }) => payload)).toEqual([
            { problem_id: "two-sum", title: "1. Two Sum", tags: ["Array"], wrong_answer_count: 2, last_submission_result: "Wrong Answer", accepted: false },
        ]);
    });

    it("is a page to come back to until it is solved, at the address of the tab it came from", async () => {
        const extension = await Extension.up();
        const tab = extension.chrome.open(PAGE);
        await extension.reports(report(), tab);
        await extension.naps();
        expect(told(extension)).toMatchObject([{ content_id: "https://leetcode.com/problems/two-sum", url: "https://leetcode.com/problems/two-sum/", completion_pct: 0, duration_spent_s: 90 }]);
        await extension.reports(report({ accepted: true }), tab);
        await extension.naps();
        expect(told(extension)).toMatchObject([{ completion_pct: 100 }]);
    });

    it("is not heard from a private window", async () => {
        const extension = await Extension.up();
        const secret = extension.chrome.window(PAGE, { incognito: true });
        expect(await extension.reports(report(), secret)).toBe(false);
        expect(extension.heard("LEETCODE_CONTEXT_UPDATE")).toEqual([]);
    });

    it("is read with care", () => {
        expect(readProblem({ id: "two-sum", title: "1. Two\u202E Sum", tags: ["Array", 7, "", ...Array.from({ length: 20 }, () => "x")], wrong: -3.5, last: "<script>", accepted: "yes" })).toEqual({
            id: "two-sum", title: "1. Two Sum", tags: ["Array", ...Array.from({ length: 7 }, () => "x")], wrong: 0, last: null, accepted: false,
        });
        expect(readProblem({ id: "two-sum", wrong: 1e9 })?.wrong).toBe(1_000);
    });

    it.each([null, "x", {}, { id: "../../etc" }, { id: "" }, { id: "a".repeat(121) }])("is none if it has no name: %j", (said) => {
        expect(readProblem(said)).toBeNull();
    });
});
