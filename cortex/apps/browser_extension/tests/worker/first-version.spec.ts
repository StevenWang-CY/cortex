/** The journal of the first version is read once, when the update has come. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { FIRST_VERSION } from "../../worker/participant/first-version";
import type { Chrome, Tab } from "../support/chrome";
import { toDo } from "../support/commands";
import { type Command, EPOCH, Extension, HALF_PAST_THREE as NOW } from "../support/extension";

const PAGE = "https://docs.parser.test/split";

interface Record { readonly id: string; readonly state: string; readonly inverse: object | string; readonly capability?: "highlight_tab" | "open_url" }

afterEach(() => { vi.useRealTimers(); });

/** What the first version had written when the browser was updated. `more` puts up the tabs, and tells what it knew about them. */
async function updated(more: (chrome: Chrome) => readonly Record[]): Promise<{ readonly extension: Extension; readonly commands: readonly Command[] }> {
    const extension = new Extension(), { chrome } = extension;
    const records = more(chrome);
    const commands = await Promise.all(records.map(({ id, capability = "open_url" as const }) => toDo({ id, capability, target: PAGE, epoch: EPOCH, now: NOW - 5_000 })));
    const listed = commands.map(({ manifest, authorization }, index) => {
        const { id, state, inverse } = records[index] ?? { id: "", state: "", inverse: {} };
        const key = `${authorization.authorization_id}:step-1`;
        return [key, {
            operation_key: key, intervention_id: id, action_id: "step-1", authorization_id: authorization.authorization_id,
            manifest_sha256: manifest.manifest_sha256, state, updated_at_unix_ms: NOW - 5_000,
            inverse_payload_json: typeof inverse === "string" ? inverse : JSON.stringify(inverse),
        }] as const;
    });
    await chrome.local.set({
        [FIRST_VERSION]: {
            version: 1, operations: Object.fromEntries(listed),
            attempt_counters: Object.fromEntries([
                ...listed.flatMap(([, { authorization_id }], index) => [[`${authorization_id}:step-1:apply`, 1], [`old-undo-${index}:step-1:restore`, 3]]),
                // Another step counts for itself.
                ["another:step-2:apply", 9],
            ]),
        },
    });
    return { extension, commands };
}

async function meet(extension: Extension): Promise<void> {
    await extension.wakes();
    await extension.meets();
}

const opened = (tab: number) => ({ tabId: tab, stagingUrl: "about:blank#cortex-created-tab=1", url: PAGE, createdAfterUnixMs: NOW - 5_000 });
const undo = async (extension: Extension, command: Command | undefined) => (command ? extension.undoes(command) : undefined);

it("leaves a tab that was opened before the update, because its number may belong to another one, and says so", async () => {
    let tab: Tab | undefined;
    const { extension, commands: [command] } = await updated((chrome) => {
        chrome.window();
        tab = chrome.open(PAGE, { active: false });
        return [{ id: "int_1", state: "applied", inverse: opened(tab.id) }];
    });
    await meet(extension);
    // The number that was used before is not used again.
    expect(await undo(extension, command)).toMatchObject({ phase: "restore", disposition: "left", attempt: 4 });
    expect(extension.chrome.tabs).toContain(tab);
});

it("knows that it is gone when no page of that site is open", async () => {
    const { extension, commands: [command] } = await updated((chrome) => {
        chrome.window();
        return [{ id: "int_1", state: "applied", inverse: opened(7) }];
    });
    await meet(extension);
    expect(await undo(extension, command)).toMatchObject({ disposition: "gone" });
});

it("does not do again what the first version did or refused", async () => {
    const { extension, commands } = await updated((chrome) => {
        chrome.window();
        return [
            { id: "int_1", state: "applied", inverse: opened(1) },
            { id: "int_2", state: "failed", inverse: { noEffect: true } },
            { id: "int_3", state: "restored", inverse: opened(2) },
        ];
    });
    await meet(extension);
    for (const command of commands) await extension.says("INTERVENTION_APPLY", command);
    expect(extension.chrome.opened).toEqual([]);
});

it("looks for a tab that was being opened when the first version ended", async () => {
    const { extension } = await updated((chrome) => {
        chrome.window();
        chrome.open("about:blank#cortex-created-tab=1", { active: false });
        return [{ id: "int_1", state: "applying", inverse: { ...opened(0), tabId: undefined } }];
    });
    await meet(extension);
    expect(extension.receipts).toMatchObject([{ phase: "apply", status: "failed", inverse_payload_json: '{"cortexEffectMayExist":true}' }]);
    expect(extension.chrome.tabs).toHaveLength(2);
});

it("does not go back to a tab, because it cannot know the page again", async () => {
    const { extension, commands: [command] } = await updated((chrome) => {
        const from = chrome.window("https://example.org/writing"), to = chrome.open(PAGE);
        return [{ id: "int_1", state: "applied", capability: "highlight_tab", inverse: { targetTabId: to.id, priorActiveTabId: from.id, priorUrl: "https://example.org/writing" } }];
    });
    await meet(extension);
    expect(await undo(extension, command)).toMatchObject({ disposition: "left" });
    expect(extension.chrome.front?.pages).toEqual([PAGE]);
    expect(JSON.stringify(await extension.journal())).not.toContain("example.org/writing");
});

describe("a record nobody can read", () => {
    it.each<[string, Pick<Record, "state" | "inverse">]>([
        ["a state there never was", { state: "somewhere", inverse: {} }],
        ["no way to undo it", { state: "applied", inverse: "{ unreadable" }],
    ])("costs only itself, but counts as damage: %s", async (_, broken) => {
        const { extension, commands: [good, bad] } = await updated((chrome) => {
            chrome.window();
            return [{ id: "int_1", state: "applied", inverse: opened(7) }, { id: "int_2", ...broken }];
        });
        await meet(extension);
        expect(await undo(extension, good)).toMatchObject({ disposition: "gone" });
        expect(await undo(extension, bad)).toMatchObject({ status: "failed", error_code: "memory_lost" });
    });

    it("is not mistaken for an empty journal", async () => {
        const extension = new Extension();
        await extension.chrome.local.set({ [FIRST_VERSION]: "damaged" });
        await meet(extension);
        expect((await extension.journal()).damaged).toBe(true);
    });
});

it("is read once, and then gone", async () => {
    const { extension } = await updated((chrome) => {
        chrome.window();
        return [{ id: "int_1", state: "applied", inverse: opened(1) }];
    });
    await meet(extension);
    expect(await extension.chrome.local.get(FIRST_VERSION)).toEqual({});
    await extension.naps();
    expect((await extension.journal()).entries.map(({ step }) => step)).toEqual(["int_1:step-1"]);
});

it("stays until the new journal is written", async () => {
    const { extension } = await updated((chrome) => {
        chrome.window();
        return [{ id: "int_1", state: "applied", inverse: opened(1) }];
    });
    extension.chrome.diskIsFull();
    await meet(extension);
    expect(Object.keys(await extension.chrome.local.get(FIRST_VERSION))).toEqual([FIRST_VERSION]);
    extension.chrome.works();
    await extension.naps();
    expect(await extension.chrome.local.get(FIRST_VERSION)).toEqual({});
});
