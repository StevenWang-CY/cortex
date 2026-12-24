/** What this window adds to the protocol. The protocol itself is told in `stories.test.ts`. */
import { mkdirSync, mkdtempSync, promises as fs, readdirSync, readFileSync, realpathSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { type Kept, NOTHING_KEPT } from "@countermand/journal";
import type { ActionReceipt, InterventionReceiptBatch } from "@shared/generated/cortex_schemas";
import { EditorParticipant } from "../src/participant/participant";
import { WindowJournal } from "../src/participant/window-journal";
import { carryOn, resume } from "./editor/acts";
import { commandFor, commandsIn, DAEMON, LINE, OTHER, SHOWN, WALL, WINDOW } from "./editor/commands";
import { Memento } from "./editor/extension";
import { newWorld, type World } from "./editor/vscode";
import type { EditorWindow } from "./editor/window";
import { remove } from "./soon";

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

let folder: string;
let world: World;
let editor: EditorWindow;
let memory: Memento;
let command: Awaited<ReturnType<typeof commandsIn>>;
let participant: EditorParticipant;
let sent: InterventionReceiptBatch[];
let troubles: string[];
/** What VS Code remembers of the window. */
let before: { readonly name: string; readonly holder: string };

beforeEach(async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: WALL });
    folder = realpathSync(mkdtempSync(path.join(tmpdir(), "cortex-participant-")));
    command = await commandsIn(folder);
    world = newWorld();
    world.folders = [folder];
    editor = world.window;
    editor.opens(path.join(folder, "prior.ts"), 7);
    memory = new Memento();
    [sent, troubles] = [[], []];
    before = { name: WINDOW, holder: "" };
    await start();
});
afterEach(() => {
    participant.dispose();
    vi.useRealTimers();
    remove(folder);
});

const journals = (): string => path.join(folder, "journals");
async function itsJournal(): Promise<WindowJournal> {
    const journal = await WindowJournal.take(journals(), { before, session: "" }, NOTHING_KEPT, Date.now());
    before = { name: journal.name, holder: journal.holder };
    return journal;
}

/** The window opens, or is back with the tabs it had. */
async function start(journal = itsJournal()): Promise<void> {
    participant = new EditorParticipant({
        journal: await journal, memory, boot: "00000000-0000-0000-0000-00000000000e",
        send: (batch) => sent.push(batch),
        trouble: (what) => troubles.push(what),
    });
}
async function restart(): Promise<void> {
    participant.dispose();
    await start();
}

const receipts = (): ActionReceipt[] => sent.flatMap((batch) => batch.receipts);
const told = (): string[] => receipts().map(({ phase, status, error_code: code }) => [phase, status, code].filter(Boolean).join(" "));
/** How the last undo ended, in the words of the wire and in those for the person. */
const ending = (): unknown => receipts().map(({ disposition, verification_detail: detail }) => [disposition, detail]).at(-1);
/** What is written down, once all that has happened is dealt with. */
async function kept(): Promise<Kept> {
    await participant.state({});
    const [file = ""] = readdirSync(journals()).filter((name) => name.endsWith(".json"));
    return JSON.parse(readFileSync(path.join(journals(), file), "utf8")) as Kept;
}
const phases = async (): Promise<string[]> => (await kept()).entries.map(({ phase }) => phase);
const later = (milliseconds: number): void => { vi.setSystemTime(Date.now() + milliseconds); };
const DO = (): Promise<void> => participant.do(command("do").payload);
const UNDO = (): Promise<void> => participant.undo(command("undo").payload);
const IS_SHOWN = `prior.ts [${SHOWN}:${LINE}]`;
const AS_BEFORE = "[prior.ts:7]";

describe("commands", () => {
    beforeEach(() => participant.connected(DAEMON));

    it("are carried out in the order in which they came, however long one takes to check", async () => {
        void DO();
        await UNDO();
        expect(told()).toEqual(["apply succeeded", "restore succeeded"]);
        expect(editor.log).toEqual([`show ${SHOWN}:${LINE}`, "show prior.ts:7", `close ${SHOWN}`]);
        expect(editor.looks).toBe(AS_BEFORE);
    });

    it("do not wait for ever for one before them, for example because Git never gets ready", async () => {
        await DO();
        vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"], now: WALL });
        const activate = vi.fn(() => new Promise(() => undefined));
        world.extensions.set("vscode.git", { activate });
        const { type, payload } = command("do something else");
        void participant.do((await commandFor(carryOn("github.com/somebody/parser", SHOWN, 2), { type, payload })).payload);
        const undoing = UNDO();
        await vi.waitUntil(() => activate.mock.calls.length > 0);
        await vi.advanceTimersByTimeAsync(10_000);
        await undoing;
        expect([told(), editor.looks]).toEqual([["apply succeeded", "apply failed cannot_prepare", "restore succeeded"], AS_BEFORE]);
    });

    it.each([
        ["are only what was approved, letter for letter", "do, tampered with"],
        ["are only the steps that were approved", "do, with another step than was approved"],
    ])("%s", async (_what, name) => {
        await participant.do(command(name).payload);
        expect([told(), editor.looks, troubles.length]).toEqual([[], AS_BEFORE, 1]);
    });

    it("are worth nothing after their time, also if the clock is set back then", async () => {
        later(HOUR);
        await DO();
        later(-HOUR);
        await DO();
        // That is nobody's mistake, so there is nothing to write down about it.
        expect([told(), editor.looks, troubles]).toEqual([[], AS_BEFORE, []]);
    });

    it("are not held up by one that makes no sense", async () => {
        await Promise.all([participant.do({}), participant.undo({ actions: 3 }), participant.state({}), participant.rejected({}), DO()]);
        expect([told(), editor.looks]).toEqual([["apply succeeded"], IS_SHOWN]);
    });

    it("are answered with one report in each message, under the command it answers", async () => {
        await DO();
        const { authorization, manifest } = command("do").payload as Record<string, Record<string, unknown>>;
        expect(sent).toMatchObject([{
            intervention_id: manifest?.intervention_id, manifest_sha256: manifest?.manifest_sha256,
            authorization_id: authorization?.authorization_id, receipts: [{ phase: "apply", boot_id: "00000000-0000-0000-0000-00000000000e" }],
        }]);
    });

    it("say nothing about where a file is, or was, also when they fail", async () => {
        editor.afterwards = () => Promise.reject(new Error(`cannot open file://${folder}/${SHOWN}`));
        await DO();
        editor.afterwards = () => Promise.resolve();
        await UNDO();
        await DO();
        editor.afterwards = () => Promise.reject(new Error(`Could NOT open editor for "file://${folder}/prior.ts"`));
        await participant.undo(command("undo, by another command").payload);
        expect(told().length).toBeGreaterThan(2);
        expect(JSON.stringify(sent)).not.toContain(folder);
    });
});

describe("what Cortex may do here", () => {
    const no = { execution_mode: "suggest_only" }, yes = { execution_mode: "authorized" };
    beforeEach(() => participant.connected(DAEMON));

    it("is nothing while it may only suggest, and says so", async () => {
        await participant.settings(no);
        await DO();
        expect([told(), editor.looks]).toEqual([["apply failed execution_mode_denied"], AS_BEFORE]);
    });

    it("is what somebody has pressed for, in every other mode and before it has said anything", async () => {
        await DO();
        expect(editor.looks).toBe(IS_SHOWN);
        await participant.settings(no);
        await participant.settings(yes);
        await UNDO();
        expect(told()).toEqual(["apply succeeded", "restore succeeded"]);
    });

    /** The same command, agreed to under another consent. */
    const doneUnder = (revision: number): Promise<void> => {
        const { payload } = command("do");
        return participant.do({ ...payload, authorization: { ...payload.authorization as object, consent_revision: revision } });
    };

    it.each([
        ["nothing on a consent that was taken back", 7, 6, "apply failed consent_withdrawn"],
        ["what somebody has agreed to under the oldest consent that counts", 7, 7, "apply succeeded"],
        ["what somebody has agreed to under the very first one, if none was ever taken back", undefined, 0, "apply succeeded"],
    ])("is %s", async (_what, oldest, given, answer) => {
        if (oldest !== undefined) await participant.settings({ minimum_consent_revision: oldest });
        await doneUnder(given);
        expect(told()).toEqual([answer]);
    });

    it.each([
        ["is not given back by a later word of the same Cortex", DAEMON, { minimum_consent_revision: 0 }, "apply failed consent_withdrawn"],
        ["is not given back by a word that is not about it", DAEMON, yes, "apply failed consent_withdrawn"],
        ["is counted anew by another Cortex", "another", { minimum_consent_revision: 0 }, "apply succeeded"],
        ["is counted from the beginning by another Cortex that does not mention it", "another", yes, "apply succeeded"],
    ])("consent that was taken back %s", async (_what, epoch, says, answer) => {
        await participant.settings({ minimum_consent_revision: 1_000 });
        await participant.connected(epoch);
        await participant.settings(says);
        await participant.connected(DAEMON);
        await doneUnder(0);
        expect(told()).toEqual([answer]);
    });

    it("counts also if it cannot be written down, and the log says so", async () => {
        vi.spyOn(memory, "update").mockRejectedValueOnce(new Error("no space left on device"));
        await participant.settings(no);
        await DO();
        expect([told(), troubles]).toEqual([["apply failed execution_mode_denied"], ["settings: Error: no space left on device"]]);
    });

    it("is not changed by a message without settings", async () => {
        await participant.settings(no);
        await participant.settings({ sensitivity: "low" });
        await DO();
        expect(told()).toEqual(["apply failed execution_mode_denied"]);
    });

    it("is not forgotten by a window that reloads, nor unknown to one that is new", async () => {
        await participant.settings(no);
        await restart();
        await participant.connected(DAEMON);
        // Cortex has said nothing yet.
        await DO();
        expect([told(), editor.looks]).toEqual([["apply failed execution_mode_denied"], AS_BEFORE]);

        participant.dispose();
        await start(WindowJournal.take(journals(), { before: null, session: "" }, NOTHING_KEPT, WALL));
        await participant.settings({ execution_mode: "authorized", minimum_consent_revision: 0 });
        await restart();
        await participant.connected(DAEMON);
        await participant.do(command("do something else").payload);
        expect(told().at(-1)).toBe("apply succeeded");
    });

    it("never stands in the way of taking something back", async () => {
        await DO();
        await participant.settings({ ...no, minimum_consent_revision: 1_000 });
        await UNDO();
        expect(editor.looks).toBe(AS_BEFORE);
    });

    it("is nothing where nothing can be written down, and it says so at once", async () => {
        participant.dispose();
        await start(Promise.resolve(WindowJournal.unwritten()));
        await participant.connected(DAEMON);
        await DO();
        expect([told(), editor.looks]).toEqual([["apply failed cannot_remember"], AS_BEFORE]);
        expect(receipts()[0]?.verification_detail).toBe("VS Code could not write down how to undo it");
    });
});

it("a report says how long it took, by a clock that nobody sets", async () => {
    await participant.connected(DAEMON);
    editor.afterwards = () => new Promise((resolve) => { setTimeout(resolve, 60); });
    const before = performance.now();
    await DO();
    const took = performance.now() - before, [receipt] = receipts();
    expect(receipt?.duration_ms).toBeGreaterThanOrEqual(55);
    expect(receipt?.duration_ms).toBeLessThanOrEqual(took);
    expect(Number(receipt?.ended_at_mono_ns) - Number(receipt?.started_at_mono_ns)).toBeGreaterThanOrEqual(55_000_000);
});

describe("a report", () => {
    const ids = (): string[] => receipts().map(({ receipt_id: id }) => String(id));
    beforeEach(async () => {
        await participant.connected(DAEMON);
        await DO();
    });

    it("is repeated until it is heard", async () => {
        await participant.connected(DAEMON);
        await participant.connected(DAEMON);
        expect(new Set(ids()).size).toBe(1);
        expect(ids()).toHaveLength(3);
    });

    it.each([
        ["is not repeated if Cortex will never take it", { final: true }, 1],
        ["is repeated if it was only not taken this time", { final: false }, 2],
        ["is repeated if nothing is said about that", {}, 2],
    ])("%s", async (_what, how, times) => {
        await participant.rejected({ reason: "unknown_authorization", receipt_ids: ids(), ...how });
        await participant.connected(DAEMON);
        expect(ids()).toHaveLength(times);
    });

    it("is not dropped because another one is", async () => {
        await participant.rejected({ final: true, receipt_ids: ["rcpt_another"] });
        await participant.connected(DAEMON);
        expect(ids()).toHaveLength(2);
    });
});

describe("an undo that has waited for this window", () => {
    /** The window was closed all the while, and is back with the tabs it had. */
    async function isBackAfter(milliseconds: number, meanwhile: () => void = () => undefined): Promise<void> {
        await participant.connected(DAEMON);
        await DO();
        meanwhile();
        await restart();
        later(milliseconds);
        // Cortex greets the window first, and then hands it what has been waiting.
        await participant.connected(DAEMON);
        await UNDO();
    }

    it("is carried out if somebody asked for it a few minutes ago", async () => {
        await isBackAfter(9 * MINUTE);
        expect(ending()).toEqual(["undone", `VS Code closed ${SHOWN} again`]);
        expect(editor.looks).toBe(AS_BEFORE);
    });

    it("leaves what they have in sight if that was longer ago", async () => {
        await isBackAfter(11 * MINUTE);
        expect(ending()).toEqual(["left", "The file was in use and stays"]);
        expect(editor.looks).toBe(IS_SHOWN);
    });

    // Cortex may go on asking for four weeks.
    it.each([1, 23, 25, 7 * 24 + 1, 28 * 24])("closes after %f hours what lies behind another file", async (hours) => {
        await isBackAfter(hours * HOUR, () => editor.opens(path.join(folder, "prior.ts"), 7));
        expect(ending()).toEqual(["undone", `VS Code closed ${SHOWN} again`]);
        expect(editor.looks).toBe(AS_BEFORE);
    });

    it("is not answered from an empty memory if the memory could not be read", async () => {
        await participant.connected(DAEMON);
        await DO();
        participant.dispose();
        const [file = ""] = readdirSync(journals());
        writeFileSync(path.join(journals(), file), "{ unreadable");
        await start();
        await participant.connected(DAEMON);
        later(6 * DAY);
        await restart();
        await participant.connected(DAEMON);
        await UNDO();
        expect([told().at(-1), editor.looks]).toEqual(["restore failed memory_lost", IS_SHOWN]);
    });
});

describe("a change that nobody has asked about for a month", () => {
    beforeEach(async () => {
        await participant.connected(DAEMON);
        await DO();
        later(31 * DAY);
        await participant.connected(DAEMON);
    });

    it("is still remembered when Cortex is back", async () => expect(await phases()).toEqual(["done"]));

    it("is let go of when there is something new to remember: it stays, and where the person was is forgotten", async () => {
        await participant.do(command("do something else, a month later").payload);
        const { entries } = await kept();
        expect(entries.map(({ phase, inverse }) => [phase, Object.keys(inverse).length > 0])).toEqual([["left", false], ["done", true]]);
        expect(editor.looks).toBe(`prior.ts ${SHOWN} [${OTHER}:2]`);
    });
});

describe("everything", () => {
    beforeEach(async () => {
        await participant.connected(DAEMON);
        void DO();
    });

    it("can be forgotten, in its turn: what stands stays, and nothing is done twice", async () => {
        await participant.forget();
        expect([await phases(), told(), editor.looks]).toEqual([[], ["apply succeeded"], IS_SHOWN]);
        editor.opens(path.join(folder, "prior.ts"), 7);
        await DO();
        expect([told(), editor.looks]).toEqual([["apply succeeded"], `[prior.ts:7] ${SHOWN}`]);
    });

    it("is not said to be forgotten if it cannot be erased, and what comes after that goes on", async () => {
        await participant.state({});
        const rename = vi.spyOn(fs, "rename").mockRejectedValueOnce(new Error("no space left on device"));
        await expect(participant.forget()).rejects.toThrow("no space left on device");
        rename.mockRestore();
        await UNDO();
        expect([await phases(), editor.looks]).toEqual([["undone"], AS_BEFORE]);
    });
});

describe("a file that was shown", () => {
    beforeEach(async () => {
        await participant.connected(DAEMON);
        await DO();
    });
    const target = (): string => path.join(folder, SHOWN);

    it.each<[string, () => void]>([
        ["closed it", () => editor.closes(SHOWN)],
        ["closed it with everything beside it", () => editor.closesGroup()],
    ])("is the person's own if they have %s and opened it again later", async (_what, does) => {
        does();
        expect(await phases()).toEqual(["undone"]);
        editor.opens(path.join(folder, "prior.ts"), 7);
        editor.opens(target(), LINE);
        await UNDO();
        expect(ending()).toEqual(["gone", "It is gone already"]);
        expect(editor.looks).toBe(IS_SHOWN);
    });

    it("is known to be closed also by a window that has reloaded since", async () => {
        editor.closes(SHOWN);
        await participant.state({});
        await restart();
        editor.opens(target(), LINE);
        await participant.connected(DAEMON);
        await UNDO();
        expect(editor.looks).toBe(IS_SHOWN);
    });

    it("is the person's own if its tab did not come back with the window, and they have opened it since", async () => {
        participant.dispose();
        editor.closes(SHOWN);
        await start();
        editor.opens(target(), LINE);
        await participant.connected(DAEMON);
        await UNDO();
        expect(ending()).toEqual(["gone", "It is gone already"]);
        expect(editor.looks).toBe(IS_SHOWN);
    });

    it("is not taken for closed as long as VS Code has not said which tabs there are", async () => {
        participant.dispose();
        editor.isKnown = false;
        await start();
        expect(await phases()).toEqual(["done"]);
        editor.isKnown = true;
        editor.groupsChanged.fire({});
        await participant.connected(DAEMON);
        await UNDO();
        expect(ending()).toEqual(["undone", `VS Code closed ${SHOWN} again`]);
    });

    it("is still the same if its tab is moved, or others are opened and closed", async () => {
        editor.drags();
        writeFileSync(path.join(folder, "more.ts"), "\n");
        editor.opens(path.join(folder, "more.ts"));
        editor.closes("more.ts");
        expect(await phases()).toEqual(["done"]);
        await UNDO();
        expect(ending()).toEqual(["undone", `VS Code closed ${SHOWN} again`]);
        expect(editor.looks).toBe(AS_BEFORE);
    });

    it("is the person's own if they give it another name", async () => {
        editor.renames(target(), path.join(folder, "reader.ts"));
        expect(await phases()).toEqual(["left"]);
        await UNDO();
        expect(ending()).toEqual(["left", "It was left as it is"]);
        expect(editor.looks).toBe(`prior.ts [reader.ts:${LINE}]`);
    });

    it("is told apart from what was never done", async () => {
        await participant.settings({ execution_mode: "suggest_only" });
        await participant.do(command("do something else").payload);
        editor.renames(target(), path.join(folder, "reader.ts"));
        expect([await phases(), troubles]).toEqual([["left", "failed"], []]);
    });

    it("is untouched if another file gets another name", async () => {
        mkdirSync(path.join(folder, "target"));
        editor.renames(path.join(folder, "target"), path.join(folder, "goal"));
        editor.renames(path.join(folder, "prior.ts"), path.join(folder, "before.ts"));
        expect(await phases()).toEqual(["done"]);
        await UNDO();
        expect(ending()).toEqual(["undone", `VS Code closed ${SHOWN} again`]);
        expect(editor.looks).toBe("[before.ts:7]");
    });

    it("is not followed any more once the extension has stopped", async () => {
        participant.dispose();
        expect([editor.tabsChanged.heard, editor.groupsChanged.heard, editor.renaming.heard]).toEqual([0, 0, 0]);
        editor.closes(SHOWN);
        expect(await phases()).toEqual(["done"]);
    });
});

it("a file in a folder that gets another name is the person's own", async () => {
    const { type, payload } = command("do");
    const inner = path.join(folder, "src");
    mkdirSync(inner);
    writeFileSync(path.join(inner, "deep.ts"), "line\n".repeat(20));
    await participant.connected(DAEMON);
    await participant.do((await commandFor(resume(path.join(inner, "deep.ts"), 9), { type, payload })).payload);
    editor.renames(inner, path.join(folder, "lib"));
    expect(await phases()).toEqual(["left"]);
    expect(editor.looks).toBe("prior.ts [deep.ts:9]");
});
