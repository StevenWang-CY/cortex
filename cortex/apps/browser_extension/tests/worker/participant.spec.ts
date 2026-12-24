/** What Cortex may change in this browser, and how it is taken back, over the line and through the whole worker. */
import { describe, expect, it, vi } from "vitest";
import { digestOf } from "../../worker/address";
import type { Chrome, Tab } from "../support/chrome";
import { toDo, toUndo } from "../support/commands";
import { type Command, EPOCH, Extension, INSTANCE } from "../support/extension";

const PAGE = "https://docs.parser.test/split";
const HOUR = 3_600_000, DAY = 24 * HOUR;
const NEXT_EPOCH = "00000000-0000-4000-8000-00000000000b";

/** The tab that was opened for the person. */
const theirs = ({ chrome }: Extension) => chrome.tab(chrome.opened[0]);

describe("opening a page", () => {
    it("opens it behind what the person is doing", async () => {
        const extension = await Extension.up(), { chrome } = extension;
        const [mine] = chrome.tabs;
        const [receipt] = await extension.does({ target: PAGE });
        expect(receipt).toMatchObject({ phase: "apply", status: "succeeded", verification_detail: "The page is open in a new tab" });
        expect(chrome.urls()).toEqual(["https://example.org/first", PAGE]);
        expect(mine?.active).toBe(true);
    });

    it("searches for exactly the words on the card", async () => {
        const extension = await Extension.up();
        await extension.does({ capability: "search_error", target: "TypeError: 'int' & 50%", metadata: { search_query: "something else" } });
        expect(extension.chrome.urls()[1]).toBe("https://www.google.com/search?q=TypeError%3A%20'int'%20%26%2050%25");
    });

    it.each(["javascript:alert(1)", "file:///etc/passwd", "chrome://settings", "data:text/html,x", "", "not an address"])("refuses %j", async (target) => {
        const extension = await Extension.up();
        const [receipt] = await extension.does({ target });
        expect(receipt).toMatchObject({ status: "failed", error_code: "no_address" });
        expect(extension.chrome.opened).toEqual([]);
    });

    it("leaves private windows alone", async () => {
        const extension = await Extension.up();
        extension.chrome.window("https://example.org/", { incognito: true });
        const [receipt] = await extension.does({ target: PAGE });
        expect(receipt).toMatchObject({ status: "failed", error_code: "private_window" });
        expect(extension.chrome.opened).toEqual([]);
    });

    it("does nothing without a window", async () => {
        const extension = new Extension();
        await extension.wakes();
        await extension.meets();
        const [receipt] = await extension.does({ target: PAGE });
        expect(receipt).toMatchObject({ status: "failed", error_code: "no_window" });
    });

    it("closes the tab again if the page cannot be called up, and says that nothing changed", async () => {
        const extension = await Extension.up();
        extension.chrome.refuses("tabs.update");
        const [receipt] = await extension.does({ target: PAGE });
        expect(receipt).toMatchObject({ status: "failed", error_code: "not_opened", inverse_payload_json: '{"noEffect":true}' });
        expect(extension.chrome.tabs).toHaveLength(1);
    });

    it("says that nobody can be sure if it cannot even close it", async () => {
        const extension = await Extension.up();
        extension.chrome.refuses(/tabs\.(update|remove)/);
        const [receipt] = await extension.does({ target: PAGE });
        expect(receipt).toMatchObject({ status: "failed", error_code: "interrupted", inverse_payload_json: '{"cortexEffectMayExist":true}' });
    });
});

describe("taking a page back", () => {
    it("closes the tab, wherever the site has sent it meanwhile", async () => {
        const extension = await Extension.up();
        const [, command] = await extension.does({ target: PAGE });
        await extension.goes(theirs(extension), "https://docs.parser.test/en/latest/split.html");
        expect(await extension.undoes(command)).toMatchObject({ phase: "restore", status: "succeeded", disposition: "undone", verification_detail: "The tab is closed again" });
        expect(extension.chrome.urls()).toEqual(["https://example.org/first"]);
    });

    it("closes it although it is being read, if the person says so", async () => {
        const extension = await Extension.up();
        const [, command] = await extension.does({ target: PAGE });
        await extension.passes(60_000);
        extension.chrome.look(theirs(extension));
        expect(await extension.undoes(command)).toMatchObject({ disposition: "undone" });
    });

    it("leaves it if nobody asked and it was looked at", async () => {
        const extension = await Extension.up();
        const [, command] = await extension.does({ target: PAGE });
        await extension.passes(60_000);
        extension.chrome.look(theirs(extension));
        expect(await extension.undoes(command, { reason: "startup_recovery" })).toMatchObject({ disposition: "left", verification_detail: "You have used this tab since" });
        expect(extension.chrome.tabs).toHaveLength(2);
    });

    it("leaves it if somebody was there, even when they have left again", async () => {
        const extension = await Extension.up(), { chrome } = extension;
        const [first] = chrome.tabs;
        const [, command] = await extension.does({ target: PAGE });
        const tab = theirs(extension);
        await extension.passes(60_000);
        chrome.look(tab);
        await extension.goes(tab, "https://docs.parser.test/join");
        if (first) chrome.look(first);
        expect(await extension.undoes(command)).toMatchObject({ disposition: "left", verification_detail: "You have used this tab since" });
        expect(chrome.tabs).toContain(tab);
    });

    it.each([200, 1_500, 4_900, 60_000])("leaves it if somebody was there, also if they went there %i ms after it was opened", async (soon) => {
        for (const reason of ["startup_recovery", "partial_compensation", "timed_out"]) {
            const extension = await Extension.up(), { chrome } = extension, [first] = chrome.tabs;
            const [, command] = await extension.does({ target: PAGE });
            await extension.passes(soon);
            chrome.look(theirs(extension));
            if (first) chrome.look(first);
            expect(await extension.undoes(command, { reason })).toMatchObject({ disposition: "left", verification_detail: "You have used this tab since" });
            expect(chrome.tabs).toHaveLength(2);
        }
    });

    it("leaves it if somebody was there, also if the clock was set back in between", async () => {
        const extension = await Extension.up(), { chrome } = extension, [first] = chrome.tabs;
        const [, command] = await extension.does({ target: PAGE });
        vi.setSystemTime(Date.now() - HOUR);
        chrome.look(theirs(extension));
        if (first) chrome.look(first);
        expect(await extension.undoes(command, { reason: "startup_recovery" })).toMatchObject({ disposition: "left" });
        expect(chrome.tabs).toHaveLength(2);
    });

    it("leaves it if somebody was there, also in a browser that does not write down when", async () => {
        const extension = await Extension.up(), { chrome } = extension, [first] = chrome.tabs;
        chrome.blind = true;
        const [, command] = await extension.does({ target: PAGE });
        await extension.passes(60_000);
        chrome.look(theirs(extension));
        if (first) chrome.look(first);
        await extension.settles();
        expect(await extension.undoes(command, { reason: "startup_recovery" })).toMatchObject({ disposition: "left" });
        // And if they ask for it, the page may still ask them.
        const [, another] = await extension.does({ id: "int_2", target: "https://example.net/form" });
        const form = chrome.tab(chrome.opened[1]);
        chrome.look(form);
        chrome.types(form);
        if (first) chrome.look(first);
        await extension.settles();
        await extension.says("INTERVENTION_RESTORE", toUndo(another, INSTANCE));
        await extension.passes(5_000);
        expect([extension.receipts.at(-1)?.error_code, chrome.tabs.includes(form)]).toEqual(["page_asks", true]);
    });

    it("closes it if nobody was there, however long ago it was opened, and wherever its site has gone meanwhile", async () => {
        const extension = await Extension.up(), { chrome } = extension;
        const [, command] = await extension.does({ target: PAGE });
        await extension.passes(HOUR);
        chrome.slides(theirs(extension), "https://docs.parser.test/news");
        chrome.sends(theirs(extension), "https://another.test/");
        await extension.passes(HOUR);
        expect(await extension.undoes(command, { reason: "startup_recovery" })).toMatchObject({ disposition: "undone" });
        expect(chrome.tabs).toHaveLength(1);
    });

    it.each<[string, Partial<Tab>]>([["muted", { muted: true }], ["put into a group", { group: 7 }]])("leaves it if nobody asked and somebody has %s it without going there", async (_, done) => {
        const extension = await Extension.up();
        const [, command] = await extension.does({ target: PAGE });
        Object.assign(theirs(extension), done);
        expect(await extension.undoes(command, { reason: "startup_recovery" })).toMatchObject({ disposition: "left", verification_detail: "You have used this tab since" });
        expect(await extension.does({ id: "int_2", target: PAGE }).then(([, another]) => extension.undoes(another))).toMatchObject({ disposition: "undone" });
        expect(extension.chrome.tabs).toHaveLength(2);
    });

    it.each(["user_undo", "startup_recovery"])("leaves it if they have pinned it, whoever wants it back: %s", async (reason) => {
        const extension = await Extension.up();
        const [, command] = await extension.does({ target: PAGE });
        theirs(extension).pinned = true;
        expect(await extension.undoes(command, { reason })).toMatchObject({ disposition: "left", verification_detail: "You have pinned this tab" });
        expect(extension.chrome.tabs).toHaveLength(2);
    });

    it("knows its tab again although only the extension was loaded anew", async () => {
        const extension = await Extension.up(), { chrome } = extension;
        const [, command] = await extension.does({ target: PAGE });
        chrome.api.runtime.reload();
        await extension.settles();
        await extension.meets();
        expect(await extension.undoes(command)).toMatchObject({ disposition: "undone", verification_detail: "The tab is closed again" });
        expect(chrome.tabs).toHaveLength(1);
    });

    it("never takes a tab for its own because it shows the same page", async () => {
        const extension = await Extension.up(), { chrome } = extension;
        const [, command] = await extension.does({ target: PAGE });
        chrome.close(theirs(extension));
        const another = chrome.open(PAGE);
        expect(await extension.undoes(command)).toMatchObject({ disposition: "gone", verification_detail: "The tab was closed already" });
        expect(chrome.tabs).toContain(another);
    });

    it.each(["nobody has looked at it", "somebody was on it"])("says that it did not work if the tab stays, and works when it is asked again: %s", async (how) => {
        const extension = await Extension.up();
        const [, command] = await extension.does({ target: PAGE });
        if (how === "somebody was on it") extension.chrome.look(theirs(extension));
        extension.chrome.refuses("tabs.remove");
        expect(await extension.undoes(command)).toMatchObject({ status: "failed", error_code: "not_closed" });
        extension.chrome.works();
        expect(await extension.undoes(command, { id: "undo-2" })).toMatchObject({ disposition: "undone" });
        expect(extension.chrome.tabs).toHaveLength(1);
    });
});

describe("a page whose address its site has changed", () => {
    const THERE = "https://docs.parser.test/en/latest/split.html";
    type Meanwhile = (chrome: Chrome, tab: Tab) => void;

    /** The page is agreed to, somebody goes there while something becomes of its address, and three seconds later they press Undo. */
    async function undone({ before, meanwhile, heavy = false }: { readonly before?: Meanwhile; readonly meanwhile?: Meanwhile; readonly heavy?: boolean }) {
        const extension = await Extension.up(), { chrome } = extension;
        if (before) before(chrome, {} as Tab);
        chrome.heavy = heavy;
        const [, command] = await extension.does({ target: PAGE });
        const tab = theirs(extension);
        chrome.look(tab);
        await extension.settles();
        meanwhile?.(chrome, tab);
        await extension.passes(3_000);
        return [await extension.undoes(command), extension] as const;
    }

    it.each<[string, Parameters<typeof undone>[0]]>([
        ["the site has answered with another address", { before: (chrome) => { chrome.forwards.set(PAGE, THERE); } }],
        ["the page has sent them on", { meanwhile: (chrome, tab) => { chrome.sends(tab, THERE); } }],
        ["the page has sent them on twice", { meanwhile: (chrome, tab) => { chrome.sends(tab, "https://docs.parser.test/latest/"); chrome.sends(tab, THERE); } }],
        ["the page wrote into its address while it was loading", { heavy: true, meanwhile: (chrome, tab) => { chrome.slides(tab, `${PAGE}?sei=1`); chrome.loads(tab); } }],
        ["they are at another place on the same page", { meanwhile: (chrome, tab) => { chrome.slides(tab, `${PAGE}#examples`); } }],
    ])("is closed again if they say so: %s", async (_, scene) => {
        const [receipt, { chrome }] = await undone(scene);
        expect(receipt).toMatchObject({ disposition: "undone", verification_detail: "The tab is closed again" });
        expect(chrome.urls()).toEqual(["https://example.org/first"]);
    });

    it("is closed again if they say so, although the site had changed it before they came, long after it had loaded", async () => {
        const extension = await Extension.up(), { chrome } = extension;
        const [, command] = await extension.does({ target: PAGE });
        await extension.passes(60_000);
        chrome.slides(theirs(extension), THERE);
        await extension.settles();
        await extension.naps();
        chrome.look(theirs(extension));
        expect(await extension.undoes(command)).toMatchObject({ disposition: "undone" });
    });

    it.each<[string, Parameters<typeof undone>[0]]>([
        ["they have followed a link", { meanwhile: (chrome, tab) => { chrome.go(tab, "https://docs.parser.test/join"); } }],
        ["they have followed a link, and that page has written into its address", { heavy: true, meanwhile: (chrome, tab) => { chrome.go(tab, "https://docs.parser.test/join"); chrome.slides(tab, "https://docs.parser.test/join?ref=1"); chrome.loads(tab); } }],
        ["the page took them somewhere else without loading anew, once it was there", { meanwhile: (chrome, tab) => { chrome.slides(tab, "https://docs.parser.test/join"); } }],
        ["they went back to a page that had sent them on before", { meanwhile: (chrome, tab) => { chrome.go(tab, "https://docs.parser.test/a"); chrome.sends(tab, "https://docs.parser.test/b"); chrome.go(tab, "https://docs.parser.test/c"); chrome.turn(tab, -1); } }],
    ])("is theirs, even if they ask for it back: %s", async (_, scene) => {
        const [receipt, { chrome }] = await undone(scene);
        expect(receipt).toMatchObject({ disposition: "left", verification_detail: "You have used this tab since" });
        expect(chrome.tabs).toHaveLength(2);
    });
});

describe("a page that asks before it lets itself be closed", () => {
    async function asked(): Promise<readonly [Extension, Command]> {
        const extension = await Extension.up();
        const [, command] = await extension.does({ target: PAGE });
        await extension.passes(60_000);
        extension.chrome.look(theirs(extension));
        extension.chrome.types(theirs(extension));
        await extension.says("INTERVENTION_RESTORE", toUndo(command, INSTANCE));
        return [extension, command];
    }

    it("holds nobody up: within ten seconds it is said why, and what comes next is done", async () => {
        const [extension] = await asked();
        const waiting = extension.receipts.length;
        await extension.passes(10_000);
        expect(extension.receipts.slice(waiting)).toMatchObject([{ phase: "restore", status: "failed", error_code: "page_asks", retryable: true, verification_detail: "The page asks before it lets itself be closed" }]);
        expect((await extension.does({ id: "int_2", target: "https://example.net/next" }))[0]).toMatchObject({ status: "succeeded" });
    });

    it("does not keep a no from Cortex waiting", async () => {
        const [extension] = await asked();
        await extension.says("SETTINGS_SYNC", { execution_mode: "suggest_only", minimum_consent_revision: 9 });
        expect((await extension.chrome.local.get("allowed")).allowed).toMatchObject({ mode: "suggest_only", consent: 9 });
        await extension.passes(10_000);
        expect((await extension.does({ id: "int_2", target: PAGE }))[0]).toMatchObject({ error_code: "execution_mode_denied" });
    });

    it.each(["at once", "after the worker has slept"])("is never closed over their head, however often Undo is pressed: %s", async (when) => {
        const [extension, command] = await asked(), { chrome } = extension;
        await extension.passes(10_000);
        if (when !== "at once") await extension.naps();
        const answer = await extension.undoes(command, { id: "undo-2" });
        expect(answer).toMatchObject({ disposition: "left", verification_detail: "The page did not let itself be closed" });
        expect([chrome.calls.filter((call) => call === "tabs.remove").length, chrome.urls()]).toEqual([1, ["https://example.org/first", PAGE]]);
    });

    it("goes on asking as long as nobody has answered: the same undo hears that again, and only another one gives up", async () => {
        const [extension, command] = await asked(), { chrome } = extension;
        await extension.passes(10_000);
        const { length } = extension.receipts;
        for (const seconds of [30, 60]) {
            await extension.passes(seconds * 1_000);
            // Cortex repeats an undo that has not worked by itself, and nobody has decided anything yet.
            await extension.says("INTERVENTION_RESTORE", toUndo(command, INSTANCE));
        }
        expect(extension.receipts.slice(length - 1)).toMatchObject([1, 2, 3].map(() => ({ status: "failed", error_code: "page_asks" })));
        expect(chrome.calls.filter((call) => call === "tabs.remove")).toHaveLength(1);
        expect(await extension.undoes(command, { id: "undo-2" })).toMatchObject({ disposition: "left" });
    });

    it("says by itself that it is closed, also if they took their time to agree", async () => {
        const [extension] = await asked();
        await extension.passes(45_000);
        extension.chrome.decides(theirs(extension), true);
        await extension.passes(1_000);
        expect(extension.receipts.at(-1)).toMatchObject({ phase: "restore", status: "already_complete", disposition: "gone" });
        expect(extension.chrome.tabs).toHaveLength(1);
    });

    it("is closed if they say so, and then that is said", async () => {
        const [extension, command] = await asked();
        extension.chrome.decides(theirs(extension), true);
        await extension.passes(1_000);
        expect(extension.receipts.at(-1)).toMatchObject({ disposition: "undone" });
        expect(await extension.undoes(command, { id: "undo-2" })).toMatchObject({ disposition: "gone" });
    });
});

describe("a look that fails", () => {
    it("is no proof that a tab is gone: the undo is not given up", async () => {
        const extension = await Extension.up();
        const [, command] = await extension.does({ target: PAGE });
        extension.chrome.refuses("tabs.get", "the browser is busy");
        expect(await extension.undoes(command)).toMatchObject({ status: "failed", retryable: true });
        extension.chrome.works();
        expect(await extension.undoes(command, { id: "undo-2" })).toMatchObject({ disposition: "undone" });
        expect(extension.chrome.tabs).toHaveLength(1);
    });

    it("is no proof either that they have moved on", async () => {
        const extension = await Extension.up(), { chrome } = extension;
        const [from] = chrome.tabs;
        const to = chrome.open("https://docs.example.org/reference", { active: false });
        const [, command] = await extension.does({ capability: "highlight_tab", metadata: { tab_id: to.id } });
        chrome.refuses("tabs.get", "the browser is busy");
        expect(await extension.undoes(command)).toMatchObject({ status: "failed", retryable: true });
        chrome.works();
        expect(await extension.undoes(command, { id: "undo-2" })).toMatchObject({ disposition: "undone" });
        expect(from?.active).toBe(true);
    });
});

describe("a browser that takes its time", () => {
    /** The call begins when it is made, and its answer comes much later. */
    const slow = (extension: Extension, name: string, milliseconds: number, begins: "at once" | "later" = "at once") => {
        extension.chrome.around = async (call, work) => {
            if (call !== name) return work();
            const answer = begins === "at once" ? work() : undefined;
            await new Promise((resolve) => { setTimeout(resolve, milliseconds); });
            return answer ?? work();
        };
    };

    it("is not waited for longer than ten seconds, and nobody claims to know what became of it", async () => {
        const extension = await Extension.up();
        slow(extension, "tabs.create", 3_600_000);
        await extension.says("INTERVENTION_APPLY", await toDo({ id: "int_1", target: PAGE, epoch: EPOCH }));
        await extension.passes(9_000);
        expect(extension.receipts).toEqual([]);
        await extension.passes(1_000);
        expect(extension.receipts).toMatchObject([{ status: "failed", error_code: "interrupted", inverse_payload_json: '{"cortexEffectMayExist":true}' }]);
    });

    it("is not waited for any longer when it takes something back: that did not work, and what comes next is done", async () => {
        const extension = await Extension.up();
        const [, command] = await extension.does({ target: PAGE });
        slow(extension, "tabs.remove", 3_600_000, "later");
        await extension.says("INTERVENTION_RESTORE", toUndo(command, INSTANCE));
        await extension.says("INTERVENTION_APPLY", await toDo({ id: "int_2", target: "https://example.net/next", epoch: EPOCH }));
        await extension.passes(9_000);
        expect(extension.receipts).toHaveLength(1);
        await extension.passes(1_000);
        expect(extension.receipts.slice(1)).toMatchObject([{ phase: "restore", status: "failed", error_code: "interrupted", retryable: true }, { phase: "apply", status: "succeeded" }]);
    });

    it("says nothing is there only once that is so: a tab that comes late is closed again", async () => {
        const extension = await Extension.up();
        const command = await toDo({ id: "int_1", target: PAGE, epoch: EPOCH });
        slow(extension, "tabs.create", 30_000, "later");
        await extension.says("INTERVENTION_APPLY", command);
        await extension.passes(12_000);
        expect(await extension.undoes(command)).toMatchObject({ phase: "restore", status: "failed", retryable: true });
        await extension.passes(20_000);
        expect(extension.chrome.urls()).toEqual(["https://example.org/first"]);
        expect(await extension.undoes(command, { id: "undo-2" })).toMatchObject({ disposition: "nothing" });
        expect(extension.chrome.opened).toHaveLength(1);
    });
});

describe("a tab that was opened by a worker which ended before it knew the tab's number", () => {
    /** There is a blank tab, and a new worker that has to find out whose it is. `meanwhile` happens before it begins. */
    async function orphan(meanwhile: (chrome: Extension["chrome"], tab: Tab) => void = () => undefined) {
        const extension = await Extension.up(), { chrome } = extension;
        chrome.around = async (call, work) => {
            const answer = await work();
            if (call !== "tabs.create") return answer;
            chrome.over = true;
            return new Promise(() => undefined);
        };
        const [, command] = await extension.does({ target: PAGE });
        const tab = chrome.tab(chrome.opened[0]);
        meanwhile(chrome, tab);
        chrome.works();
        await extension.naps();
        return { extension, chrome, tab, command };
    }

    it("is found by the page it shows, which only Cortex uses", async () => {
        const { extension, chrome, command } = await orphan();
        expect(await extension.undoes(command)).toMatchObject({ disposition: "undone" });
        expect(chrome.urls()).toEqual(["https://example.org/first"]);
    });

    it("is found as well if the browser was not even there yet", async () => {
        const { extension, chrome, command } = await orphan((_, tab) => { Object.assign(tab, { pages: [], at: -1, going: tab.pages[0] }); });
        expect(await extension.undoes(command)).toMatchObject({ disposition: "undone" });
        expect(chrome.urls()).toEqual(["https://example.org/first"]);
    });

    it("is nobody else's, although somebody has looked at it, and goes also if nobody asks", async () => {
        const { extension, chrome, command } = await orphan((there, tab) => { there.look(tab); });
        expect(await extension.undoes(command, { reason: "startup_recovery" })).toMatchObject({ disposition: "undone" });
        expect(chrome.urls()).toEqual(["https://example.org/first"]);
    });

    it("stays if there are two that look like it, for nobody can tell which one it is", async () => {
        const { extension, chrome, command } = await orphan((there, tab) => { there.duplicate(tab); });
        expect(await extension.undoes(command)).toMatchObject({ status: "failed", error_code: "cannot_tell" });
        expect(chrome.tabs).toHaveLength(3);
    });
});

describe("after the browser was closed and started anew", () => {
    const LATEST = "https://docs.parser.test/en/latest/split.html";

    async function restarted(sentOn = PAGE): Promise<readonly [Extension, Command]> {
        const extension = await Extension.up();
        const [, command] = await extension.does({ target: PAGE });
        if (sentOn !== PAGE) await extension.goes(theirs(extension), sentOn);
        await extension.restarts();
        await extension.meets();
        return [extension, command];
    }

    it.each([PAGE, LATEST, "https://www.parser.test/"])("a tab of that site may be their own, so it stays, and that is said: %s", async (shows) => {
        const [extension, command] = await restarted(shows);
        expect(await extension.undoes(command)).toMatchObject({ disposition: "left", verification_detail: "The browser was started anew since, and this tab could be your own" });
        expect(extension.chrome.urls()).toContain(shows);
    });

    /** The site sends whoever comes to it to another domain, or its page does that. */
    async function elsewhere(how: "the site" | "its page", there = "https://library.test/paper/7"): Promise<readonly [Extension, Command]> {
        const extension = await Extension.up(), { chrome } = extension;
        if (how === "the site") chrome.forwards.set(PAGE, there);
        const [, command] = await extension.does({ target: PAGE });
        if (how === "its page") chrome.sends(theirs(extension), there);
        await extension.settles();
        await extension.restarts();
        await extension.meets();
        return [extension, command];
    }

    it.each(["the site", "its page"] as const)("it is not called closed because %s had sent it on to another domain", async (how) => {
        const [extension, command] = await elsewhere(how);
        expect(await extension.undoes(command)).toMatchObject({ disposition: "left", verification_detail: "The browser was started anew since, and this tab could be your own" });
        expect(extension.chrome.urls()).toContain("https://library.test/paper/7");
    });

    it.each(["at home", "elsewhere"])("it is gone if no page of that site is open any more: %s", async (where) => {
        const [extension, command] = await (where === "at home" ? restarted() : elsewhere("the site")), { chrome } = extension;
        for (const tab of [...chrome.tabs]) if (!tab.active) chrome.close(tab);
        expect(await extension.undoes(command)).toMatchObject({ disposition: "gone", verification_detail: "The page is no longer open" });
    });

    it("nobody claims to know that it is closed if nobody knows where its site had sent it", async () => {
        const extension = await Extension.up(), { chrome } = extension;
        chrome.slow = true;
        const [, command] = await extension.does({ target: PAGE });
        // The browser is closed before the site has answered.
        await extension.sleeps();
        chrome.forwards.set(PAGE, "https://library.test/paper/7");
        chrome.arrives(theirs(extension));
        chrome.waiting.length = 0;
        await extension.restarts();
        await extension.meets();
        expect(await extension.undoes(command)).toMatchObject({ disposition: "left", verification_detail: "The browser was started anew since, and nobody can tell whether the page is still open" });
    });

    it("nothing of where a site has sent the tab is written down but its domain", async () => {
        const extension = await Extension.up(), { chrome } = extension;
        chrome.forwards.set(PAGE, "https://library.test/paper/7?key=secret");
        await extension.does({ target: PAGE });
        const journal = JSON.stringify(await extension.journal());
        expect([journal.includes("library.test"), journal.includes("paper/7"), journal.includes("secret")]).toEqual([true, false, false]);
    });

    it("nobody is taken back to another tab either", async () => {
        const extension = await Extension.up(), { chrome } = extension;
        const to = chrome.open("https://docs.example.org/reference", { active: false });
        const [, command] = await extension.does({ capability: "highlight_tab", metadata: { tab_id: to.id } });
        await extension.restarts();
        await extension.meets();
        expect(await extension.undoes(command)).toMatchObject({ disposition: "left", verification_detail: "The browser was started anew since" });
        expect(chrome.front?.pages).toEqual(["https://docs.example.org/reference"]);
    });
});

describe("bringing a tab forward", () => {
    async function two() {
        const extension = await Extension.up(), { chrome } = extension;
        const from = chrome.window("https://example.org/writing");
        const to = chrome.open("https://docs.example.org/reference", { active: false });
        return { extension, chrome, from, to, metadata: { tab_id: to.id, page: await digestOf("https://docs.example.org/reference") } };
    }

    it("shows it, and goes back when asked", async () => {
        const { extension, from, to, metadata } = await two();
        const [receipt, command] = await extension.does({ capability: "highlight_tab", metadata });
        expect(receipt).toMatchObject({ status: "succeeded", verification_detail: "The tab is in front" });
        expect(to.active).toBe(true);
        expect(await extension.undoes(command)).toMatchObject({ disposition: "undone", verification_detail: "You are back where you were" });
        expect(from.active).toBe(true);
    });

    it("refuses if the tab shows another page by now, or is gone", async () => {
        const { extension, chrome, to, metadata } = await two();
        await extension.goes(to, "https://example.net/");
        expect((await extension.does({ id: "a", capability: "highlight_tab", metadata }))[0]).toMatchObject({ error_code: "tab_unavailable" });
        chrome.close(to);
        expect((await extension.does({ id: "b", capability: "highlight_tab", metadata }))[0]).toMatchObject({ error_code: "tab_unavailable" });
        expect((await extension.does({ id: "c", capability: "highlight_tab" }))[0]).toMatchObject({ error_code: "tab_unavailable" });
    });

    it("has nothing to do, and later nothing to undo, if it is in front already", async () => {
        const { extension, from } = await two();
        const [receipt, command] = await extension.does({ capability: "highlight_tab", metadata: { tab_id: from.id } });
        expect(receipt).toMatchObject({ status: "already_complete" });
        expect(await extension.undoes(command)).toMatchObject({ status: "already_complete" });
        expect(from.active).toBe(true);
    });

    it("crosses windows both ways", async () => {
        const extension = await Extension.up(), { chrome } = extension;
        const there = chrome.window("https://example.org/other-window");
        const behind = chrome.open("https://docs.example.org/reference", { active: false });
        const here = chrome.window("https://example.org/writing");
        const [, command] = await extension.does({ capability: "highlight_tab", metadata: { tab_id: behind.id } });
        expect(chrome.front).toBe(behind);
        await extension.undoes(command);
        expect(chrome.front).toBe(here);
        expect(there.active).toBe(true);
    });

    it("goes back to the tab also if its page goes by another address by now", async () => {
        const { extension, chrome, from, metadata } = await two();
        const [, command] = await extension.does({ capability: "highlight_tab", metadata });
        chrome.slides(from, "https://example.org/writing#unread=3");
        expect(await extension.undoes(command)).toMatchObject({ disposition: "undone" });
        expect(from.active).toBe(true);
    });

    it("finds the tab also if its page is at another place by now", async () => {
        const { extension, to, metadata } = await two();
        extension.chrome.slides(to, "https://docs.example.org/reference#split");
        expect((await extension.does({ capability: "highlight_tab", metadata }))[0]).toMatchObject({ status: "succeeded" });
    });

    it("goes back also if only the extension was loaded anew since", async () => {
        const { extension, chrome, from, metadata } = await two();
        const [, command] = await extension.does({ capability: "highlight_tab", metadata });
        chrome.api.runtime.reload();
        await extension.settles();
        await extension.meets();
        expect(await extension.undoes(command)).toMatchObject({ disposition: "undone" });
        expect(from.active).toBe(true);
    });

    it("goes back to the tab also if the window they came from is closed", async () => {
        const extension = await Extension.up(), { chrome } = extension;
        const there = chrome.window("https://example.org/other-window");
        const behind = chrome.open("https://docs.example.org/reference", { active: false });
        const here = chrome.window("https://example.org/writing");
        const [, command] = await extension.does({ capability: "highlight_tab", metadata: { tab_id: behind.id } });
        chrome.close(here);
        expect(await extension.undoes(command)).toMatchObject({ disposition: "undone" });
        expect(there.active).toBe(true);
    });

    it.each(["in front", "around the tab"])("never touches a private window: %s", async (which) => {
        const { extension, chrome, from, metadata } = await two();
        const secret = chrome.window("https://example.org/", { incognito: true });
        const behind = chrome.open("https://example.org/reference", { active: false });
        if (which === "around the tab") chrome.look(from);
        const [receipt] = await extension.does({ capability: "highlight_tab", metadata: which === "in front" ? metadata : { tab_id: behind.id } });
        expect(receipt).toMatchObject({ status: "failed", error_code: "private_window" });
        expect(secret.active).toBe(true);
    });

    type Two = Awaited<ReturnType<typeof two>>;
    it.each<[string, string, (all: Two) => void]>([
        ["they moved on", "You have moved on to another tab since", ({ chrome }) => { chrome.open("https://example.org/third"); }],
        ["they went back by themselves", "You had gone back already", ({ chrome, from }) => { chrome.look(from); }],
        ["where they came from is gone", "The tab you came from is no longer there", ({ chrome, from }) => { chrome.close(from); }],
    ])("stays where they are if %s", async (_, detail, meanwhile) => {
        const all = await two(), { extension, chrome, metadata } = all;
        const [, command] = await extension.does({ capability: "highlight_tab", metadata });
        meanwhile(all);
        const { front } = chrome;
        expect(await extension.undoes(command)).toMatchObject({ status: "already_complete", verification_detail: detail });
        expect(chrome.front).toBe(front);
    });

    const THERE_SINCE = { disposition: "left", verification_detail: "You have been there since, so it stays in front" };

    it("drags nobody back who did not ask, except right after", async () => {
        const { extension, from, to, metadata } = await two();
        const [, first] = await extension.does({ id: "a", capability: "highlight_tab", metadata });
        expect(await extension.undoes(first, { reason: "partial_compensation" })).toMatchObject({ phase: "compensate", disposition: "undone" });
        expect(from.active).toBe(true);
        const [, second] = await extension.does({ id: "b", capability: "highlight_tab", metadata });
        await extension.passes(60_000);
        expect(await extension.undoes(second, { reason: "startup_recovery" })).toMatchObject(THERE_SINCE);
        expect(to.active).toBe(true);
    });

    it("drags nobody back either who asked so long ago that they may think otherwise by now", async () => {
        const { extension, from, to, metadata } = await two();
        const [, command] = await extension.does({ capability: "highlight_tab", metadata });
        await extension.passes(1_000);
        const asked = toUndo(command, INSTANCE);
        await extension.passes(10 * 60_000);
        await extension.says("INTERVENTION_RESTORE", asked);
        expect(extension.receipts.at(-1)).toMatchObject(THERE_SINCE);
        expect([to.active, from.active]).toEqual([true, false]);
    });

    it.each<[string, string, (all: Two) => void]>([
        ["they went back by themselves", "You had gone back already", ({ chrome, from }) => { chrome.look(from); }],
        ["they moved on", "You have moved on to another tab since", ({ chrome }) => { chrome.open("https://example.org/third"); }],
    ])("says nobody was there all the while if %s", async (_, detail, meanwhile) => {
        const all = await two(), { extension, metadata } = all;
        const [, command] = await extension.does({ capability: "highlight_tab", metadata });
        await extension.passes(60_000);
        meanwhile(all);
        expect(await extension.undoes(command, { reason: "startup_recovery" })).toMatchObject({ verification_detail: detail });
    });

    it("keeps no address of a page the person was on", async () => {
        const { extension, metadata } = await two();
        await extension.does({ capability: "highlight_tab", metadata });
        expect(JSON.stringify(await extension.journal())).not.toContain("example.org/writing");
    });
});

it("carries commands out in the order in which they came", async () => {
    const extension = await Extension.up();
    const command = await toDo({ id: "int_1", target: PAGE, epoch: EPOCH });
    // Checking the first one takes longer than checking the second.
    extension.line.say("INTERVENTION_APPLY", command);
    await extension.says("INTERVENTION_RESTORE", toUndo(command, INSTANCE));
    expect(extension.receipts.map(({ phase, status }) => [phase, status])).toEqual([["apply", "succeeded"], ["restore", "succeeded"]]);
    expect(extension.chrome.tabs).toHaveLength(1);
});

describe("what Cortex lets this browser do", () => {
    it("is still known after the worker has slept", async () => {
        const extension = await Extension.up({ settings: { execution_mode: "suggest_only", minimum_consent_revision: 3 } });
        await extension.naps({ settings: null });
        expect((await extension.does({ target: PAGE, consent: 3 }))[0]).toMatchObject({ status: "failed", error_code: "execution_mode_denied" });
        await extension.says("SETTINGS_SYNC", { execution_mode: "authorized" });
        expect((await extension.does({ id: "int_2", target: PAGE, consent: 2 }))[0]).toMatchObject({ error_code: "consent_withdrawn" });
        expect(extension.chrome.opened).toEqual([]);
    });

    it("never becomes more because an older word arrives later", async () => {
        const extension = await Extension.up({ settings: { minimum_consent_revision: 5 } });
        await extension.says("SETTINGS_SYNC", { minimum_consent_revision: 4 });
        expect((await extension.does({ target: PAGE, consent: 4 }))[0]).toMatchObject({ error_code: "consent_withdrawn" });
    });

    it("begins anew with another Cortex, which counts from the beginning", async () => {
        const extension = await Extension.up({ settings: { minimum_consent_revision: 5 } });
        await extension.hangsUp();
        await extension.passes(500);
        await extension.meets({ epoch: NEXT_EPOCH });
        expect((await extension.does({ target: PAGE, epoch: NEXT_EPOCH }))[0]).toMatchObject({ status: "succeeded" });
    });

    it("counts although it could not be written down", async () => {
        const extension = await Extension.up();
        extension.chrome.diskIsFull();
        await extension.says("SETTINGS_SYNC", { execution_mode: "suggest_only", minimum_consent_revision: 9 });
        extension.chrome.works();
        expect((await extension.does({ target: PAGE }))[0]).toMatchObject({ error_code: "execution_mode_denied" });
        await extension.says("SETTINGS_SYNC", { execution_mode: "authorized" });
        expect((await extension.does({ id: "int_2", target: PAGE, consent: 8 }))[0]).toMatchObject({ error_code: "consent_withdrawn" });
        expect(extension.chrome.opened).toEqual([]);
    });

    it("counts although nobody can read or write what was allowed before", async () => {
        const extension = await Extension.up();
        await extension.sleeps();
        // The worker has only just begun, and has not read anything yet.
        extension.chrome.refuses(/^storage\.local\./, "the disk is busy", (about) => JSON.stringify(about).includes("allowed"));
        await extension.wakes();
        await extension.meets({ settings: { execution_mode: "suggest_only", minimum_consent_revision: 0 } });
        extension.chrome.works();
        expect((await extension.does({ target: PAGE }))[0]).toMatchObject({ error_code: "execution_mode_denied" });
    });
});

describe("reports", () => {
    it("are repeated word for word until they are heard", async () => {
        const extension = await Extension.up();
        const [first, command] = await extension.does({ target: PAGE });
        await extension.naps();
        expect(extension.receipts).toEqual([first, first]);
        await extension.confirms(command);
        await extension.naps();
        expect(extension.receipts).toHaveLength(2);
    });

    it("that Cortex will never take are not repeated", async () => {
        const extension = await Extension.up();
        const [receipt] = await extension.does({ target: PAGE });
        await extension.says("INTERVENTION_RECEIPT_REJECTED", { receipt_ids: [receipt?.receipt_id], final: true, reason: "unknown" });
        await extension.naps();
        expect(extension.receipts).toHaveLength(1);
    });

    it.each([
        [{ final: false }],
        [{ final: true, receipt_ids: ["another"] }],
        [{ final: true, receipt_ids: "all" }],
        [{}],
    ])("are repeated after %j", async (more) => {
        const extension = await Extension.up();
        const [receipt] = await extension.does({ target: PAGE });
        await extension.says("INTERVENTION_RECEIPT_REJECTED", { receipt_ids: [receipt?.receipt_id], ...more });
        await extension.naps();
        expect(extension.receipts).toHaveLength(2);
    });
});

describe("a journal that cannot be written", () => {
    it("means that nothing is done, and nothing said", async () => {
        const extension = await Extension.up();
        extension.chrome.diskIsFull();
        expect((await extension.does({ target: PAGE }))[0]).toBeUndefined();
        expect([extension.chrome.opened, extension.receipts]).toEqual([[], []]);
    });

    it("leaves no trace of that when it can be written again", async () => {
        const extension = await Extension.up();
        extension.chrome.diskIsFull();
        await extension.does({ target: PAGE });
        extension.chrome.works();
        await extension.does({ id: "int_2", target: PAGE });
        expect((await extension.journal()).entries.map(({ step }) => step)).toEqual(["int_2:step-1"]);
    });

    it("does not stand in the way of the same command later", async () => {
        const extension = await Extension.up();
        extension.chrome.refuses(/storage\.\w+\.set/);
        const [, command] = await extension.does({ target: PAGE });
        extension.chrome.works();
        await extension.says("INTERVENTION_APPLY", command);
        expect(extension.receipts).toMatchObject([{ status: "succeeded" }]);
    });
});

it("reads what it keeps once more if that failed once", async () => {
    const extension = await Extension.up();
    const [, command] = await extension.does({ target: PAGE });
    await extension.sleeps();
    extension.chrome.refuses("storage.local.get", "the disk is busy");
    await extension.wakes();
    extension.chrome.works();
    await extension.meets();
    expect(await extension.undoes(command)).toMatchObject({ disposition: "undone" });
});

describe("as time goes by", () => {
    it.each([1, 23, 25, 48, 29 * 24])("a page is taken back although the undo had to wait %i hours, and something else was done since", async (hours) => {
        const extension = await Extension.up();
        const [, command] = await extension.does({ target: PAGE });
        await extension.confirms(command);
        await extension.sleepsFor(hours * HOUR);
        await extension.meets();
        await extension.does({ id: "int_2", target: "https://example.net/" });
        expect(await extension.undoes(command)).toMatchObject({ disposition: "undone" });
        expect(extension.chrome.urls()).not.toContain(PAGE);
    });

    it("a change of thirty days ago is let go of when something else is done, and never when Cortex has just come back", async () => {
        const extension = await Extension.up();
        const [, command] = await extension.does({ target: PAGE });
        await extension.confirms(command);
        await extension.sleepsFor(31 * DAY);
        await extension.meets();
        const steps = async () => (await extension.journal()).entries.filter(({ phase }) => phase === "done").map(({ step }) => step);
        expect(await steps()).toEqual(["int_1:step-1"]);
        await extension.does({ id: "int_2", target: "https://example.net/" });
        expect(await steps()).toEqual(["int_2:step-1"]);
        expect(extension.chrome.urls()).toContain(PAGE);
    });

    it("what Cortex keeps for good is let go of at once, and whoever asks for it all the same hears that it was left", async () => {
        const extension = await Extension.up();
        const [, command] = await extension.does({ target: PAGE });
        await extension.passes(300_000);
        await extension.confirms(command, "kept");
        expect((await extension.journal()).entries).toMatchObject([{ step: "int_1:step-1", phase: "left", inverse: {}, word: null }]);
        expect(await extension.undoes(command)).toMatchObject({ disposition: "left" });
        await extension.confirms(command, "kept");
        expect(extension.chrome.tabs).toHaveLength(2);
        await extension.sleepsFor(31 * DAY);
        await extension.meets();
        await extension.does({ id: "int_2", target: "https://example.net/" });
        expect((await extension.journal()).entries.map(({ step }) => step)).toEqual(["int_2:step-1"]);
    });

    it("part of the journal that was lost no longer matters after thirty days, and not before", async () => {
        const extension = await Extension.up();
        const [, command] = await extension.does({ target: PAGE });
        await extension.sleeps();
        await extension.chrome.local.set({ journal: { entries: "?" } });
        await extension.wakes();
        await extension.meets();
        expect(await extension.undoes(command)).toMatchObject({ status: "failed", error_code: "memory_lost" });
        await extension.sleepsFor(29 * DAY);
        await extension.meets();
        await extension.does({ id: "int_2", target: PAGE });
        expect((await extension.journal()).damaged).toBe(true);
        await extension.sleepsFor(2 * DAY);
        await extension.meets();
        await extension.does({ id: "int_3", target: PAGE });
        expect((await extension.journal()).damaged).toBe(false);
    });
});

it("takes nothing that is not a command for this browser", async () => {
    const extension = await Extension.up();
    const command = await toDo({ id: "int_1", target: PAGE, epoch: EPOCH });
    for (const [type, payload] of [
        ["INTERVENTION_APPLY", { ...command, actions: [] }], ["INTERVENTION_APPLY", {}],
        ["INTERVENTION_RESTORE", toUndo(command, "browser_somebody_else")], ["INTERVENTION_TRANSACTION_STATE", {}],
    ] as const) await extension.says(type, payload);
    expect([extension.chrome.opened, extension.receipts]).toEqual([[], []]);
});
