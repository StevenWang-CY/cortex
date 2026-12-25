/** Moving from the first version, with a row that the first version wrote. */
import { mkdtempSync, readdirSync, readFileSync, realpathSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ActionReceipt } from "@shared/generated/cortex_schemas";
import times from "../../../../contracts/participant/times.json";
import { EditorParticipant } from "../src/participant/participant";
import { forgetClosed, journalOf } from "../src/participant/window";
import { commandsIn, DAEMON, LINE, SHOWN, WALL, WINDOW } from "./editor/commands";
import { contextOf, Memento } from "./editor/extension";
import FIRST from "./editor/first-row.json";
import { newWorld, type World } from "./editor/vscode";
import type { EditorWindow } from "./editor/window";
import { remove } from "./soon";

/** Where the first version kept them, in every editor that has it. */
const FIRST_ROW = "cortex.interventionTransactionJournal.v1", FIRST_NAME = "cortex.clientInstanceId.v1";

interface Row {
    readonly operations: Record<string, Record<string, unknown>>;
    attempt_counters: Record<string, number>;
}

let folder: string;
let world: World;
let editor: EditorWindow;
let command: Awaited<ReturnType<typeof commandsIn>>;
let row: Row;
let sent: ActionReceipt[];
const open: EditorParticipant[] = [];

beforeEach(async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: WALL + 60_000 });
    folder = realpathSync(mkdtempSync(path.join(tmpdir(), "cortex-first-")));
    command = await commandsIn(folder);
    const { manifest_sha256: digest } = command("do").payload.manifest as { manifest_sha256: string };
    row = JSON.parse(JSON.stringify(FIRST).replaceAll("/workspace", folder).replaceAll(FIRST.operations["iv-1:act-1"].manifest_sha256, digest)) as Row;
    sent = [];
    world = newWorld();
    world.folders = [folder];
    editor = world.window;
    // As the first version left it.
    editor.opens(path.join(folder, "prior.ts"), 7);
    editor.opens(path.join(folder, SHOWN), LINE);
});
afterEach(() => {
    for (const one of open.splice(0)) one.dispose();
    vi.useRealTimers();
    remove(folder);
});

/** Start the window that had this name, or another one, and let Cortex greet it. */
async function start(kept: { all: Memento; window: Memento }): Promise<EditorParticipant> {
    for (const one of open.splice(0)) one.dispose();
    const journal = await journalOf(contextOf(folder, kept.window, kept.all), world.session, { error: (text: string) => { throw new Error(text); } } as never);
    const participant = new EditorParticipant({
        journal, memory: kept.all as never, boot: "00000000-0000-0000-0000-00000000000e",
        send: ({ receipts }) => sent.push(...receipts),
        trouble: () => undefined,
    });
    open.push(participant);
    await participant.connected(DAEMON);
    return participant;
}

const kept = (name = WINDOW) => ({ all: new Memento({ [FIRST_ROW]: row }), window: new Memento({ [FIRST_NAME]: name }) });
const told = (): string[] => sent.map(({ phase, status, attempt }) => `${phase} ${status} ${attempt}`);
const looks = `prior.ts [${SHOWN}:${LINE}]`;
/** Change what the row says about the file that was shown. */
function rewrite(change: object, inverse: object = {}): void {
    const { "iv-1:act-1": operation } = row.operations;
    const before = JSON.parse(String(operation?.inverse_payload_json)) as object;
    row.operations["iv-1:act-1"] = { ...operation, inverse_payload_json: JSON.stringify({ ...before, ...inverse }), ...change };
}

describe("what the first version did", () => {
    it("can still be taken back, under the name the window had", async () => {
        const participant = await start(kept());
        await participant.undo(command("undo").payload);
        // The first version did not write down whether the tab was new, so it stays.
        expect([told(), editor.looks]).toEqual([["restore succeeded 2"], `[prior.ts:7] ${SHOWN}`]);
    });

    it("is not done again", async () => {
        const participant = await start(kept());
        editor.movesTo(9);
        const { log } = editor;
        await participant.do(command("do").payload);
        expect([log, editor.looks]).toEqual([[], `prior.ts [${SHOWN}:9]`]);
    });

    it("stays undone after the next start, though the row still says otherwise", async () => {
        const mementos = kept();
        await (await start(mementos)).undo(command("undo").payload);
        editor.opens(path.join(folder, SHOWN), LINE);
        await (await start(mementos)).undo(command("undo, by another command").payload);
        expect(told().at(-1)).toBe("restore already_complete 3");
        expect(editor.looks).toBe(looks);
    });

    it("was nothing, where the file was in front already", async () => {
        const participant = await start(kept());
        const { payload } = command("undo");
        const [action] = payload.actions as Record<string, unknown>[];
        const other = FIRST.operations["iv-2:act:2"];
        await participant.undo({
            ...payload, intervention_id: other.intervention_id, manifest_sha256: other.manifest_sha256,
            actions: [{ ...action, action_id: other.action_id, original_authorization_id: other.authorization_id }],
        });
        expect([told(), editor.looks]).toEqual([["restore already_complete 2"], looks]);
    });

    it("goes back to the very selection, if that was in the same file", async () => {
        rewrite({}, { priorPath: path.join(folder, SHOWN), priorSelection: { anchorLine: 8, anchorCharacter: 1, activeLine: 9, activeCharacter: 3 } });
        const participant = await start(kept());
        await participant.undo(command("undo").payload);
        expect(editor.activeTextEditor).toMatchObject({ selection: { anchor: { line: 8, character: 1 }, active: { line: 9, character: 3 } } });
    });

    it.each([["file", { priorPath: null }], ["place in it", { priorSelection: null }]])("stays if there was no %s before", async (_what, inverse) => {
        rewrite({}, inverse);
        const participant = await start(kept());
        await participant.undo(command("undo").payload);
        expect([told(), sent[0]?.verification_detail, editor.looks]).toEqual([["restore already_complete 2"], "The place you came from is closed", looks]);
    });

    it.each([[4_000, "undone"], [40_000, "left"]])("may be taken back unasked in the same moment only: after %i ms it is %s", async (after, ending) => {
        rewrite({ updated_at_unix_ms: Date.now() - after });
        const participant = await start(kept());
        await participant.undo(command("undo, though nobody asked").payload);
        expect(sent[0]?.disposition).toBe(ending);
    });

    it.each([[LINE, "cortexEffectMayExist"], [LINE + 5, "noEffect"]])("is looked for if nobody knows what became of it, at line %i too", async (line, found) => {
        rewrite({ state: "applying" });
        editor.movesTo(line);
        await start(kept());
        expect(sent.map(({ inverse_payload_json: left }) => JSON.parse(String(left)) as unknown)).toEqual([{ [found]: true }]);
    });

    it.each([["restored", "gone"], ["failed", "nothing"]])("is not taken back if it was %s", async (state, ending) => {
        rewrite({ state });
        const participant = await start(kept());
        await participant.undo(command("undo").payload);
        expect([told(), sent[0]?.disposition, editor.looks]).toEqual([["restore already_complete 2"], ending, looks]);
    });

    it.each<[string, unknown]>([
        ["inverse_payload_json", "{ unreadable"], ["inverse_payload_json", '{"targetPath":"/a.ts"}'], ["inverse_payload_json", '{"targetLine":4}'], ["state", "another"],
        ...["intervention_id", "action_id", "authorization_id", "manifest_sha256", "state", "inverse_payload_json", "updated_at_unix_ms"].map((name) => [name, undefined] as [string, unknown]),
    ])("is not denied if its %s is %j", async (name, value) => {
        rewrite({ [name]: value });
        const participant = await start(kept());
        await participant.undo(command("undo").payload);
        expect([told(), sent[0]?.error_code, editor.looks]).toEqual([["restore failed 1"], "memory_lost", looks]);
    });

    it("is not confused with what it never did", async () => {
        const participant = await start(kept());
        await participant.undo({ ...command("undo").payload, intervention_id: "iv-3" });
        expect([told(), sent[0]?.disposition]).toEqual([["restore already_complete 100"], "nothing"]);
    });

    it("goes on counting where the first version stopped, also for a name with a colon in it", async () => {
        // Before anything was in front of it.
        const { "iv-2:act:2": other } = row.operations;
        row.operations["iv-2:act:2"] = { ...other, state: "applying" };
        row.attempt_counters = { "grant-1:act-1:apply": 1, "undo-0:act-1:restore": 5, "grant-2:act:2:apply": 1 };
        const participant = await start(kept());
        await participant.undo(command("undo").payload);
        expect(sent.map(({ idempotency_key: key }) => key)).toEqual(["grant-2:act:2:apply:2", "undo-1:act-1:restore:6"]);
    });
});

describe("the row", () => {
    it("still counts for as long as somebody may ask", async () => {
        vi.setSystemTime(WALL + times.let_go_after_ms);
        const participant = await start(kept());
        await participant.undo({ ...command("undo").payload, requested_at_unix_ms: Date.now() });
        expect([told(), editor.looks]).toEqual([["restore succeeded 2"], `[prior.ts:7] ${SHOWN}`]);
    });

    it("is there for every window that was open, for as long as somebody could ask", async () => {
        const mementos = kept("vscode_first");
        await start(mementos);
        await (await start({ ...mementos, window: new Memento({ [FIRST_NAME]: WINDOW }) })).undo(command("undo").payload);
        expect(told()).toEqual(["restore succeeded 2"]);
        expect(mementos.all.keys()).toEqual([FIRST_ROW]);
        expect(mementos.window.keys()).not.toContain(FIRST_NAME);
    });

    it("is gone after that, and what was in it as well", async () => {
        vi.setSystemTime(WALL + times.let_go_after_ms + 60_000);
        const mementos = kept();
        const participant = await start(mementos);
        expect(mementos.all.keys()).toEqual([]);
        await participant.undo({ ...command("undo").payload, requested_at_unix_ms: Date.now() });
        expect([told(), editor.looks]).toEqual([["restore already_complete 100"], looks]);
    });

    it("loses what was on a day that is erased, and so does whoever has taken it over", async () => {
        const DAY = 86_400_000, { "iv-1:act-1": one, "iv-2:act:2": other } = row.operations, first = Number(one?.updated_at_unix_ms);
        row.operations["iv-2:act:2"] = { ...other, updated_at_unix_ms: first + DAY };
        vi.setSystemTime(first + 2 * DAY);
        const mementos = kept(), participant = await start(mementos), journals = path.join(folder, "storage", "journals");
        const erased = async (from: number): Promise<string[][]> => {
            const days = [[from, from + DAY / 2]] as const;
            await participant.forget(days);
            await forgetClosed(contextOf(folder, mementos.window, mementos.all), WINDOW, days);
            const own = readdirSync(journals).map((file) => readFileSync(path.join(journals, file), "utf8")).join("");
            return [JSON.stringify(mementos.all.get(FIRST_ROW)), own].map((text) => ["iv-1", "iv-2"].filter((name) => text.includes(name)));
        };
        expect(await erased(first - DAY)).toEqual([["iv-1", "iv-2"], ["iv-1", "iv-2"]]);
        expect(await erased(first + 0.75 * DAY)).toEqual([["iv-1"], ["iv-1"]]);
        await participant.undo({ ...command("undo").payload, requested_at_unix_ms: Date.now() });
        expect(told()).toEqual(["restore succeeded 2"]);
    });

    it.each([undefined, null, 7, "row", {}, { operations: null }, { operations: {} }, { operations: { a: null, b: { state: 3 } } }])("may be %j", async (strange) => {
        await start({ all: new Memento({ [FIRST_ROW]: strange }), window: new Memento() });
        expect(sent).toEqual([]);
    });
});
