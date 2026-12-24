/** "Erase everything", pressed in Cortex: this browser erases what it keeps about the person, and says so only if that is true. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { FIRST_VERSION } from "../../worker/participant/first-version";
import { dayNamed, suggestionNamed } from "../support/documents";
import { Extension } from "../support/extension";

const TALK = "https://www.youtube.com/watch?v=talk";
const READ = { site: "youtube", what: "video", title: "A talk about parsers", url: TALK, place: { kind: "video", at: 60, of: 600 }, seconds: 30 } as const;

let extension: Extension;
afterEach(() => { vi.useRealTimers(); });

/** Somebody has used it for a while: there is a day, a suggestion, something was read, opened and let through. */
async function used() {
    extension = await Extension.up();
    const talk = extension.chrome.open(TALK);
    await extension.reports({ type: "reading", reading: { ...READ, since: Date.now() } }, talk);
    await extension.press({ type: "stay", minutes: 25 });
    await extension.press({ type: "anyway", url: TALK });
    await extension.press({ type: "site", name: "Reddit", waits: false });
    await extension.press({ type: "another site", address: "parser.example.org" });
    await extension.says("SETTINGS_SYNC", { execution_mode: "authorized", minimum_consent_revision: 0, new_tab_page: false });
    const [, command] = await extension.does({ target: "https://docs.parser.test/split" });
    await extension.says("SUGGESTION_VIEW", { ...suggestionNamed("done"), rev: 1e6 });
    return command;
}

async function forgets(question = "ask_1", between?: unknown): Promise<object | undefined> {
    const what = between === undefined ? "FORGET_EVERYTHING" : "FORGET_DAYS";
    await extension.says(what, { between }, { correlation_id: question });
    return extension.heard(what).findLast(({ correlation_id: to }) => to === question)?.payload;
}

const kept = (area: "local" | "session") => extension.chrome[area].get(null);
/** What gives the person away: a page, a goal, a Mac of theirs. */
const PERSONAL = /https?:|parser|docs|Mac Studio/;
/** What is not about them, and stays. */
const others = async () => {
    const { cortex_client_instance_id_v1: name, allowed, new_tab: page, tidied, journal, ...rest } = await kept("local");
    return { stays: { name, allowed, page, tidied, over: (journal as { readonly over: readonly unknown[] } | undefined)?.over.length }, rest };
};

it("erases everything that is about the person, and nothing else", async () => {
    await used();
    expect(Object.keys(await kept("local"))).toEqual(expect.arrayContaining(["day", "readings", "staying", "let_through", "own_sites", "journal"]));
    const { stays: before } = await others();
    expect(await forgets()).toEqual({ forgotten: true });
    expect(await others()).toEqual({ stays: { ...before, over: 1 }, rest: {} });
    expect(JSON.stringify(await kept("local"))).not.toMatch(PERSONAL);
    const shown = await extension.shown();
    expect(shown).toMatchObject({ link: "up", suggestion: null, stay: null, waiting: "Eleven sites will wait." });
    expect(shown.sites.every(({ waits }) => waits === "yes")).toBe(true);
    expect(JSON.stringify(await kept("session"))).not.toMatch(PERSONAL);
});

it("has Chrome throw its files away, for what is only removed can still be read in them", async () => {
    await used();
    const calls: string[] = [];
    extension.chrome.around = (call, work, [values]) => {
        if (call.startsWith("storage.local.")) calls.push(`${call.split(".")[2] ?? ""} ${PERSONAL.test(JSON.stringify(values ?? "")) ? "something personal" : ""}`.trim());
        return work();
    };
    await forgets();
    expect(calls.lastIndexOf("clear")).toBeGreaterThan(-1);
    expect(calls.slice(calls.lastIndexOf("clear") + 1).filter((call) => call.includes("personal"))).toEqual([]);
});

it("does not find any of it again after a sleep, nor a stay that would ring", async () => {
    await used();
    await forgets();
    expect([...extension.chrome.alarms.keys()]).toEqual(["reach"]);
    await extension.naps({ day: null });
    expect(await extension.day()).toBeUndefined();
    expect((await extension.shown()).stay).toBeNull();
    expect(extension.heard("ACTIVITY_SYNC").at(-1)?.payload).toEqual({ activities: [] });
});

it("does not hear of it again from a page that is still open: what was read before does not count any more", async () => {
    await used();
    const talk = extension.chrome.open(TALK), since = Date.now();
    const says = (visit: number, seconds: number) => extension.reports({ type: "reading", reading: { ...READ, since: visit, seconds } }, talk);
    await extension.passes(3_600_000);
    expect(await says(since, 3_600)).toBe(true);
    await forgets();
    for (const from of [since, Date.now()]) expect(await says(from, 3_615)).toBe(false);
    await extension.says("DAY_VIEW", { ...dayNamed("two Macs"), rev: 1e7 });
    expect(await says(since, 3_620)).toBe(false);
    await extension.passes(15_000);
    expect(await says(Date.now() - 10_000, 10)).toBe(true);
    expect(Object.values((await kept("local")).readings as Readonly<Record<string, object>>)).toMatchObject([{ seconds: 10 }]);
});

it("lets Cortex say anew how things stand, which it does whenever somebody says who they are", async () => {
    await used();
    const before = extension.heard("IDENTIFY").length;
    await forgets();
    expect(extension.heard("IDENTIFY")).toHaveLength(before + 1);
    // It may count its documents anew, and it may say the same as before.
    await extension.says("DAY_VIEW", dayNamed("two Macs"));
    expect(await extension.day()).toEqual(dayNamed("two Macs"));
});

it.each([
    ["the files", "storage.local.clear", ""], ["what stays could not be written again", "storage.local.set", "tidied"],
    ["nobody could remember what stays", "storage.session.set", "erasing"], ["what was changed", "storage.local.set", "journal"],
])("does not say so if that did not work, and it works the next time: %s", async (_, call, about) => {
    await used();
    const { stays } = await others();
    extension.chrome.refuses(call, "the disk is full", (values) => JSON.stringify(values).includes(about));
    expect(await forgets()).toEqual({});
    extension.chrome.works();
    expect(await forgets("ask_2")).toEqual({ forgotten: true });
    expect(await others()).toEqual({ stays: { ...stays, over: 1 }, rest: {} });
});

describe("a worker that ends while it does that", () => {
    const ENOUGH = 60, FEWEST = 5;

    it.each(["before", "after"] as const)("leaves nothing half done %s any of its calls", async (when) => {
        const bad: string[] = [];
        for (let at = 1; at < ENOUGH; at += 1) {
            await used();
            const { stays } = await others();
            let count = 0, point = "";
            extension.chrome.around = async (call, work) => {
                count += 1;
                if (count !== at) return work();
                if (when === "after") await work();
                extension.chrome.over = true;
                point = `${when} ${at}, ${call}`;
                return new Promise(() => undefined);
            };
            const answer = await forgets();
            extension.chrome.works();
            if (!point) { expect(at).toBeGreaterThan(FEWEST); break; }
            await extension.naps({ day: null });
            // Whatever became of it, this is the same browser, and what it was told about itself still holds.
            const { over: _, ...same } = (await others()).stays, { over: __, ...was } = stays;
            if (JSON.stringify(same) !== JSON.stringify(was)) bad.push(`${point}: ${JSON.stringify(same)}`);
            if (PERSONAL.test(JSON.stringify(await kept("local"))) && JSON.stringify(answer) === '{"forgotten":true}') bad.push(`${point}: it said so, and it was not true`);
            if (JSON.stringify(await forgets("ask_2")) !== '{"forgotten":true}') bad.push(`${point}: not even the second time`);
            if (PERSONAL.test(JSON.stringify(await kept("local")))) bad.push(`${point}: ${JSON.stringify(await kept("local"))}`);
        }
        expect(bad).toEqual([]);
    });
});

describe("some days", () => {
    const HOUR = 3_600_000, PAPER = "https://www.youtube.com/watch?v=another";

    /** They have used it on one day, and read another page on the next. Returns when the first use was. */
    async function twoDays(): Promise<number> {
        await used();
        const then = Date.now();
        await extension.passes(24 * HOUR);
        const page = extension.chrome.open(PAPER);
        await extension.reports({ type: "reading", reading: { ...READ, url: PAPER, title: "Another page", since: Date.now() } }, page);
        return then;
    }
    const read = async () => Object.keys((await kept("local")).readings as object);
    const steps = async () => ((await kept("local")).journal as { readonly entries: readonly { readonly step: string }[] }).entries.length;

    it("lose what was read and changed on them. The others stay whole, and so does what somebody has chosen", async () => {
        const then = await twoDays(), { own_sites: own, let_through: through } = await kept("local"), { stays: before } = await others();
        expect([(await read()).length, await steps()]).toEqual([2, 1]);
        expect(await forgets("ask_1", [[then - 3 * HOUR, then - 2 * HOUR], [then + 2 * HOUR, then + 3 * HOUR]])).toEqual({ forgotten: true });
        expect([(await read()).length, await steps()]).toEqual([2, 1]);
        expect(await forgets("ask_2", [[then - HOUR, then + HOUR]])).toEqual({ forgotten: true });
        expect([await read(), await steps()]).toEqual([["https://youtube.com/watch?v=another"], 0]);
        expect(await kept("local")).toMatchObject({ own_sites: own, let_through: through });
        expect((await others()).stays).toEqual({ ...before, over: 1 });
        // Whatever Cortex had said until then may have a goal of any day in it.
        expect(await kept("local")).not.toHaveProperty("day");
    });

    it("can be read in Chrome's files no longer either", async () => {
        const then = await twoDays(), calls: string[] = [];
        extension.chrome.around = (call, work, [values]) => {
            if (call.startsWith("storage.local.")) calls.push(`${call.split(".")[2] ?? ""} ${JSON.stringify(values ?? "").includes("v=talk") ? "of that day" : ""}`.trim());
            return work();
        };
        await forgets("ask_1", [[then - HOUR, then + HOUR]]);
        expect(calls.slice(calls.lastIndexOf("clear")).filter((call) => call !== "set")).toEqual(["clear"]);
    });

    it.each([["yesterday"], [null], [[[5, 1]]], [[["a", "b"]]], [[[1]]]])("are not guessed: %j", async (between) => {
        await used();
        const before = await kept("local");
        expect(await forgets("ask_1", between)).toEqual({});
        expect(await kept("local")).toEqual(before);
    });
});

it("does not do again what comes a second time from before", async () => {
    const command = await used(), { opened } = extension.chrome;
    await forgets();
    const [tabs, receipts] = [opened.length, extension.receipts.length];
    await extension.says("INTERVENTION_APPLY", command);
    expect([opened.length, extension.receipts.length]).toEqual([tabs, receipts]);
});

it("goes on afterwards as on the first day", async () => {
    await used();
    await forgets();
    await extension.passes(1_000);
    await extension.says("DAY_VIEW", dayNamed("two Macs"));
    const [made, command] = await extension.does({ id: "int_2", target: "https://docs.parser.test/join" });
    expect(made).toMatchObject({ status: "succeeded" });
    expect(await extension.undoes(command)).toMatchObject({ status: "succeeded", disposition: "undone" });
    await extension.press({ type: "stay", minutes: 25 });
    expect((await extension.shown()).stay).not.toBeNull();
    const url = "https://www.youtube.com/watch?v=new";
    await extension.reports({ type: "reading", reading: { ...READ, url, since: Date.now() } }, extension.chrome.open(url));
    expect(Object.keys((await kept("local")).readings as object)).toEqual(["https://youtube.com/watch?v=new"]);
});

it("also erases what the first version left behind, which an update may not have got rid of", async () => {
    extension = new Extension();
    extension.chrome.window();
    const left = { operations: { a: { inverse_payload_json: JSON.stringify({ url: "https://clinic.example/my-results?id=88" }) } }, attempt_counters: {} };
    await extension.chrome.local.set({ [FIRST_VERSION]: left });
    extension.chrome.refuses("storage.local.remove", "the disk is full", (about) => JSON.stringify(about).includes(FIRST_VERSION));
    await extension.wakes();
    await extension.meets();
    expect(await kept("local")).toHaveProperty([FIRST_VERSION]);
    extension.chrome.works();
    // The next worker tries again.
    await extension.naps();
    expect(await kept("local")).not.toHaveProperty([FIRST_VERSION]);
    await extension.chrome.local.set({ [FIRST_VERSION]: left });
    expect(await forgets()).toEqual({ forgotten: true });
    expect(JSON.stringify(await kept("local"))).not.toContain("clinic.example");
});
