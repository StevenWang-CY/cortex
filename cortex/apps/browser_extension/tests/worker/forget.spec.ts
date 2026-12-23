/** "Erase everything", pressed in Cortex: this browser erases what it keeps about the person, and says so only if that is true. */
import { afterEach, expect, it, vi } from "vitest";
import { dayNamed, suggestionNamed } from "../support/documents";
import { Extension } from "../support/extension";

const TALK = "https://www.youtube.com/watch?v=talk";
const READ = { site: "youtube", what: "video", title: "A talk about parsers", url: TALK, place: { kind: "video", at: 60, of: 600 }, seconds: 30, since: 1 } as const;

let extension: Extension;
afterEach(() => { vi.useRealTimers(); });

/** Somebody has used it for a while: there is a day, a suggestion, something was read, opened and let through. */
async function used() {
    extension = await Extension.up();
    const talk = extension.chrome.open(TALK);
    await extension.reports({ type: "reading", reading: READ }, talk);
    await extension.press({ type: "stay", minutes: 25 });
    await extension.press({ type: "anyway", url: TALK });
    await extension.press({ type: "site", name: "Reddit", waits: false });
    const [, command] = await extension.does({ target: "https://docs.parser.test/split" });
    await extension.says("SUGGESTION_VIEW", { ...suggestionNamed("done"), rev: 1e6 });
    return command;
}

async function forgets(): Promise<object | undefined> {
    await extension.says("FORGET_EVERYTHING", {}, { correlation_id: "ask_1" });
    const [answer] = extension.heard("FORGET_EVERYTHING").slice(-1);
    return answer && { payload: answer.payload, to: answer.correlation_id };
}

const kept = (area: "local" | "session") => extension.chrome[area].get(null);

it("erases everything that is about the person", async () => {
    await used();
    expect(Object.keys(await kept("local"))).toEqual(expect.arrayContaining(["day", "readings", "staying", "let_through", "journal"]));
    expect(await forgets()).toEqual({ payload: { forgotten: true }, to: "ask_1" });

    const { cortex_client_instance_id_v1: name, allowed, journal, tidied, ...others } = await kept("local");
    expect([typeof name, typeof allowed, typeof journal, tidied]).toEqual(["string", "object", "object", true]);
    expect(others).toEqual({});
    expect(JSON.stringify([allowed, journal])).not.toMatch(/https?:|parser|docs/);
    const shown = await extension.shown();
    expect(shown).toMatchObject({ link: "up", suggestion: null, stay: null, waiting: "Eleven sites wait." });
    expect(shown.sites.every(({ waits }) => waits === "yes")).toBe(true);
    expect(JSON.stringify(await kept("session"))).not.toMatch(/https?:|parser|Mac Studio/);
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

it("lets Cortex say anew how things stand, which it does whenever somebody says who they are", async () => {
    await used();
    const before = extension.heard("IDENTIFY").length;
    await forgets();
    expect(extension.heard("IDENTIFY")).toHaveLength(before + 1);
    await extension.says("DAY_VIEW", { ...dayNamed("paused"), rev: 1e7 });
    expect(await extension.day()).toMatchObject({ title: dayNamed("paused").title });
});

it.each([
    ["the readings", "storage.local.remove", "readings"], ["the day", "storage.local.remove", "day"],
    ["what they stayed on", "storage.local.remove", "staying"], ["what was changed", "storage.local.set", "journal"],
])("does not say so if %s could not be erased", async (_, call, name) => {
    await used();
    extension.chrome.refuses(call, "the disk is full", (about) => JSON.stringify(about).includes(`"${name}"`));
    expect(await forgets()).toEqual({ payload: {}, to: "ask_1" });
    expect((await kept("local"))[name]).toBeDefined();
    // And the next time it works.
    extension.chrome.works();
    expect(await forgets()).toEqual({ payload: { forgotten: true }, to: "ask_1" });
    expect(JSON.stringify(await kept("local"))).not.toMatch(/https?:/);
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
    const [made, command] = await extension.does({ id: "int_2", target: "https://docs.parser.test/join" });
    expect(made).toMatchObject({ status: "succeeded" });
    expect(await extension.undoes(command)).toMatchObject({ status: "succeeded", disposition: "undone" });
    await extension.press({ type: "stay", minutes: 25 });
    expect((await extension.shown()).stay).not.toBeNull();
    const url = "https://www.youtube.com/watch?v=new";
    await extension.reports({ type: "reading", reading: { ...READ, url } }, extension.chrome.open(url));
    expect(Object.keys((await kept("local")).readings as object)).toEqual(["https://youtube.com/watch?v=new"]);
});
