/** The whole extension, from its start to its end: a real socket, real files, and an editor window that works. */
import type * as ChildProcess from "node:child_process";
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, realpathSync, renameSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import type { ExtensionContext } from "vscode";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ActionReceipt, InterventionReceiptBatch } from "@shared/generated/cortex_schemas";
import views from "../../../../contracts/views.json";
import { RELEASES } from "../src/app";
import { Connection } from "../src/connection/connection";
import { activate } from "../src/extension";
import { VIEW } from "../src/panel/panel";
import { thisProcess } from "../src/participant/process";
import type { Snapshot } from "../src/snapshot";
import { Door, KEY, type Said } from "./door";
import { carryOn } from "./editor/acts";
import { commandFor, commandsIn, DAEMON, LINE, SHOWN, WALL, WINDOW } from "./editor/commands";
import { contextOf, Memento } from "./editor/extension";
import firstRow from "./editor/first-row.json";
import { installGit, repository } from "./editor/git";
import { newWorld, type World } from "./editor/vscode";
import { SideBarView } from "./editor/webview";
import { remove, soon } from "./soon";

/** Neither the real app nor whatever listens on its port has any part in these tests. */
const { mac } = vi.hoisted(() => ({ mac: { asked: [] as string[], opens: "/Applications/Cortex.app", usual: "ws://127.0.0.1:1" } }));
vi.mock("node:child_process", async (original) => {
    const { execFile } = await original<typeof ChildProcess>();
    return {
        execFile: (file: string, args: string[], done: (error: Error | null, text: string) => void) => {
            if (file !== "/usr/bin/open") return execFile(file, args, done);
            const wanted = args.join(" ");
            mac.asked.push(wanted);
            return setTimeout(() => done(mac.opens === wanted ? null : new Error("Unable to find application"), ""), 20);
        },
    };
});
vi.mock("../src/connection/address", async (original) => ({
    ...await original<object>(),
    get USUAL() { return mac.usual; },
}));

const DAY = views.day["two Macs"];

let folder: string;
let world: World;
let door: Door;
let side: SideBarView;
let own: Memento;
let all: Memento;
let context: ExtensionContext | null;
let command: Awaited<ReturnType<typeof commandsIn>>;

beforeEach(async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: WALL });
    Object.assign(mac, { asked: [], opens: "/Applications/Cortex.app", usual: "ws://127.0.0.1:1" });
    folder = realpathSync(mkdtempSync(path.join(tmpdir(), "cortex-extension-")));
    command = await commandsIn(folder);
    const support = path.join(process.env.HOME ?? "", "Library", "Application Support", "Cortex");
    mkdirSync(support, { recursive: true });
    writeFileSync(path.join(support, "key"), KEY);
    door = await Door.open();
    door.epoch = DAEMON;
    world = newWorld();
    world.folders = [folder];
    world.settings.set("cortex.address", door.address);
    world.window.opens(path.join(folder, "prior.ts"), 7);
    own = new Memento({ "cortex.journal": { name: WINDOW, holder: "" } });
    all = new Memento();
});
afterEach(async () => {
    // Whatever happened, nobody was interrupted by it.
    expect(world.boxes).toEqual([]);
    stop();
    await door.close();
    vi.useRealTimers();
    remove(folder);
});

async function start(): Promise<void> {
    context = contextOf(folder, own, all);
    const starting = activate(context);
    side = new SideBarView();
    world.views.get(VIEW)?.resolveWebviewView(side.view);
    side.says({ type: "ready" });
    await starting;
}

/** The window closes, or reloads. */
function stop(): void {
    for (const one of [...(context?.subscriptions ?? [])].reverse()) void one.dispose();
    context = null;
}

/** Start, and wait until Cortex knows us. */
async function meet(): Promise<void> {
    const before = said("IDENTIFY").length;
    await start();
    await soon(() => expect(said("IDENTIFY")).toHaveLength(before + 1));
}

const says = (type: string, payload: object, more?: object): void => door.send(door.guests.at(-1), type, payload, more);
const orders = (name: string): void => says(command(name).type, command(name).payload);
const seen = (): Snapshot => (side.received.at(-1) as { snapshot: Snapshot }).snapshot;
const said = (type: string): Said[] => door.said.filter((one) => one.type === type);
const receipts = (): ActionReceipt[] => said("INTERVENTION_RECEIPT").flatMap(({ payload }) => (payload as unknown as InterventionReceiptBatch).receipts);
const reported = (): string[] => receipts().map(({ phase, status }) => `${phase} ${status}`);
const IS_SHOWN = `prior.ts [${SHOWN}:${LINE}]`;
const AS_BEFORE = "[prior.ts:7]";

describe("the window", () => {
    /** Another process has its journal, and does not let go of it. */
    async function isHeld(): Promise<void> {
        await start();
        stop();
        const journals = path.join(folder, "storage", "journals"), [file = ""] = readdirSync(journals);
        const holder = (await thisProcess()).replace(/^\d+/, String(process.ppid));
        renameSync(path.join(journals, file), path.join(journals, file.replace(await thisProcess(), holder)));
        await own.update("cortex.journal", { name: WINDOW, holder });
        world.statusBar.length = 0;
    }

    it("has everything there is to see at once, however long the rest takes", async () => {
        await isHeld();
        context = contextOf(folder, own, all);
        void activate(context);
        world.views.get(VIEW)?.resolveWebviewView(side.view);
        side.says({ type: "app" });
        expect([world.statusBar.map(({ text, visible }) => [text, visible]), [...world.views.keys()]]).toEqual([[["Cortex", true]], [VIEW]]);
    });

    it("may close before the rest is there", async () => {
        await isHeld();
        const waiting = vi.spyOn(process, "kill").mockReturnValue(true);
        const starting = start();
        await soon(() => expect(waiting).toHaveBeenCalled());
        const { length } = door.guests;
        stop();
        waiting.mockImplementation(() => { throw new Error("no such process"); });
        await starting;
        await new Promise((resolve) => { setTimeout(resolve, 200); });
        expect(door.guests).toHaveLength(length);
        waiting.mockRestore();
    });
});

describe("the day", () => {
    it("is in the side bar and in the status bar as soon as Cortex sends it", async () => {
        await meet();
        expect(said("IDENTIFY")[0]?.payload).toEqual({ client_type: "vscode", client_instance_id: WINDOW, program: "Cursor" });
        says("DAY_VIEW", DAY);
        await soon(() => expect(seen().day?.title).toBe(DAY.title));
        says("DAY_VIEW", { ...views.day.paused, rev: 2 });
        await soon(() => expect(world.statusBar[0]?.text).toBe("Paused until 16:32"));
        expect(side.documents).toHaveLength(1);
        // There the build puts what the panel needs.
        expect(side.documents[0]).toContain("/extension/out/panel/panel.js");
        expect(world.statusBar[0]?.command).toBe(`${VIEW}.focus`);
    });

    it("is known to be in front of somebody for as long as the panel is open, also by a Cortex that has come later", async () => {
        await meet();
        const watched = (): unknown[] => said("PAGE_WATCH").map(({ payload }) => payload);
        await soon(() => expect(watched()).toEqual([{ page: "today", on: true }]));
        side.shows(false);
        await soon(() => expect(watched().at(-1)).toEqual({ page: "today", on: false }));
        side.shows(true);
        await soon(() => expect(watched()).toHaveLength(3));
        const before = said("IDENTIFY").length;
        door.guests.at(-1)?.close();
        await soon(() => expect(said("IDENTIFY")).toHaveLength(before + 1));
        await soon(() => expect(watched().slice(3)).toEqual([{ page: "today", on: true }]));
    });

    it("can be paused from here", async () => {
        await meet();
        side.says({ type: "pause", act: { kind: "pause", minutes: 60 } });
        await soon(() => expect(said("PAUSE_ACT")[0]?.payload).toEqual({ kind: "pause", minutes: 60 }));
    });
});

describe("a suggestion", () => {
    it("appears in the panel and nowhere else, and a press goes back to Cortex", async () => {
        await meet();
        says("DAY_VIEW", DAY);
        says("SUGGESTION_VIEW", { ...views.suggestion.proposed, ends: null });
        await soon(() => expect(seen().suggestion?.phase).toBe("proposed"));
        expect(world.statusBar.map(({ text }) => text)).toEqual(["Cortex"]);
        const { id, rev, manifest_sha256, step_ids } = views.suggestion.proposed;
        side.says({ type: "suggestion", rev, act: { id, act: "do", manifest_sha256, step_ids } });
        await soon(() => expect(said("SUGGESTION_ACT")[0]?.payload).toMatchObject({ id, act: "do", manifest_sha256, step_ids }));
        // The press is not the permission. Nothing happens until Cortex orders it.
        expect(world.window.looks).toBe(AS_BEFORE);
    });

    it("is carried out when Cortex orders it, taken back when it asks for that, and both are reported", async () => {
        await meet();
        says("SETTINGS_SYNC", { execution_mode: "authorized", minimum_consent_revision: 0 });
        orders("do");
        await soon(() => expect(reported()).toEqual(["apply succeeded"]));
        expect(world.window.looks).toBe(IS_SHOWN);
        // The report names the same clock as the line it comes on.
        expect(receipts()[0]?.boot_id).toBe(said("IDENTIFY")[0]?.boot_id);
        orders("undo");
        await soon(() => expect(reported()).toEqual(["apply succeeded", "restore succeeded"]));
        expect(world.window.looks).toBe(AS_BEFORE);
    });

    it("can be about a file that was open on another Mac", async () => {
        installGit(world, [repository(folder, { remotes: { origin: "git@github.com:somebody/parser.git" } })]);
        await meet();
        const { type, payload } = await commandFor(carryOn("github.com/somebody/parser", SHOWN, 12), command("do"));
        says(type, payload);
        await soon(() => expect(reported()).toEqual(["apply succeeded"]));
        expect(world.window.looks).toBe(`prior.ts [${SHOWN}:12]`);
    });

    it("is not carried out while Cortex may only suggest", async () => {
        await meet();
        says("SETTINGS_SYNC", { execution_mode: "suggest_only", minimum_consent_revision: 0 });
        orders("do");
        await soon(() => expect(receipts().map(({ error_code: code }) => code)).toEqual(["execution_mode_denied"]));
        expect(world.window.looks).toBe(AS_BEFORE);
    });

    it("can still be taken back after the window was reloaded, and what was not heard is said again", async () => {
        await meet();
        orders("do");
        await soon(() => expect(receipts()).toHaveLength(1));
        stop();
        await start();
        await soon(() => expect(door.types).toEqual(["AUTH", "AUTH_PROOF", "IDENTIFY", "INTERVENTION_RECEIPT", "AUTH", "AUTH_PROOF", "IDENTIFY", "INTERVENTION_RECEIPT"]));
        expect(receipts()[1]).toEqual(receipts()[0]);
        orders("undo");
        await soon(() => expect(world.window.looks).toBe(AS_BEFORE));
    });

    it("can still be taken back after somebody has added a folder to the window, which makes VS Code forget it", async () => {
        await meet();
        orders("do");
        await soon(() => expect(receipts()).toHaveLength(1));
        stop();
        own = new Memento();
        await meet();
        expect(said("IDENTIFY").map(({ payload }) => payload.client_instance_id)).toEqual([WINDOW, WINDOW]);
        orders("undo");
        await soon(() => expect(world.window.looks).toBe(AS_BEFORE));
    });

    it("is not carried out after a reload either, if Cortex could only suggest before it", async () => {
        await meet();
        says("SETTINGS_SYNC", { execution_mode: "suggest_only", minimum_consent_revision: 0 });
        await soon(() => expect(all.keys()).toEqual(["cortex.allowed"]));
        stop();
        await meet();
        orders("do");
        await soon(() => expect(receipts().map(({ error_code: code }) => code)).toEqual(["execution_mode_denied"]));
    });

    it("is not taken back from somebody who has closed it and opened it again", async () => {
        await meet();
        orders("do");
        await soon(() => expect(receipts()).toHaveLength(1));
        world.window.closes(SHOWN);
        world.window.opens(path.join(folder, SHOWN), LINE);
        orders("undo");
        await soon(() => expect(receipts().at(-1)).toMatchObject({ phase: "restore", disposition: "gone" }));
        expect(world.window.looks).toBe(IS_SHOWN);
    });

    it.each([
        ["is reported again when the line was broken", null, 2],
        ["is reported once if Cortex has confirmed that", "confirmed", 1],
        ["is reported once if Cortex will never take the report", "refused", 1],
    ])("%s", async (_what, answer, times) => {
        await meet();
        orders("do");
        await soon(() => expect(receipts()).toHaveLength(1));
        const [receipt] = receipts();
        if (answer === "confirmed") {
            says("INTERVENTION_TRANSACTION_STATE", {
                intervention_id: receipt?.intervention_id, authorization_id: receipt?.authorization_id, manifest_sha256: receipt?.manifest_sha256,
                state: "applied",
                receipt_results: [{ receipt_id: receipt?.receipt_id, action_id: receipt?.action_id, status: receipt?.status, detail: receipt?.verification_detail }],
            });
        } else if (answer === "refused") {
            says("INTERVENTION_RECEIPT_REJECTED", { receipt_ids: [receipt?.receipt_id], reason: "unknown_authorization", final: true });
        }
        // Whatever was answered is heard once a later question is.
        says("CONTEXT_REQUEST", {});
        await soon(() => expect(said("CONTEXT_RESPONSE")).toHaveLength(1));
        door.guests.at(-1)?.terminate();
        await soon(() => expect(said("IDENTIFY")).toHaveLength(2));
        orders("undo, by another command");
        await soon(() => expect(reported().at(-1)).toBe("restore succeeded"));
        expect(receipts().filter(({ phase }) => phase === "apply")).toHaveLength(times);
    });

    it("is refused at once where nothing can be written down, and the day is shown all the same", async () => {
        writeFileSync(path.join(folder, "storage"), "in the way");
        await meet();
        orders("do");
        says("DAY_VIEW", DAY);
        await soon(() => expect(seen().day?.title).toBe(DAY.title));
        await soon(() => expect(receipts().map(({ status, error_code: code }) => [status, code])).toEqual([["failed", "cannot_remember"]]));
        expect(world.window.looks).toBe(AS_BEFORE);
        expect(world.log.join("\n")).toContain("The journal cannot be kept");
    });
});

describe("what is open here", () => {
    beforeEach(() => {
        installGit(world, [repository(folder, { branch: "main", remotes: { origin: "git@github.com:somebody/parser.git" } })]);
    });

    it("is told when Cortex asks, under the number of the question", async () => {
        await meet();
        says("WORKSPACE_REPORT", {}, { correlation_id: "question-1" });
        says("CONTEXT_REQUEST", {}, { correlation_id: "question-2" });
        await soon(() => expect(door.types).toHaveLength(5));
        expect(said("WORKSPACE_REPORT")[0]).toMatchObject({
            correlation_id: "question-1",
            payload: {
                pages: [], file: { repository: "github.com/somebody/parser", path: "prior.ts", line: 7, branch: "main" },
                repositories: ["github.com/somebody/parser"],
            },
        });
        expect(said("CONTEXT_RESPONSE")[0]).toMatchObject({
            correlation_id: "question-2", payload: { editor_context: { file_path: path.join(folder, "prior.ts") } },
        });
    });

    it("comes with the time at which somebody was last in this window, because several can be open", async () => {
        /** In whole minutes since the start, because waiting for an answer takes a moment. Null if nobody was here. */
        const minute = async (): Promise<number | null> => {
            const before = said("CONTEXT_RESPONSE").length;
            says("CONTEXT_REQUEST", {});
            await soon(() => expect(said("CONTEXT_RESPONSE")).toHaveLength(before + 1));
            const at = said("CONTEXT_RESPONSE").at(-1)?.payload.used_at_unix_ms;
            return at === 0 ? null : Math.floor((Number(at) - WALL) / 60_000);
        };
        await meet();
        expect(await minute()).toBeNull();
        world.focus(true);
        vi.setSystemTime(WALL + 10 * 60_000);
        expect(await minute()).toBe(10);
        world.focus(false);
        vi.setSystemTime(WALL + 60 * 60_000);
        expect(await minute()).toBe(10);
    });

    /** Everything that was said since the greeting, without its envelope, and without a word about the panel. */
    const unasked = (): unknown[] => door.said.slice(3).filter(({ type }) => type !== "PAGE_WATCH").map(({ type, payload }) => [type, payload]);
    const inFront = (name: string): unknown => ["IN_FRONT", { file: { repository: "github.com/somebody/parser", path: name } }];

    it("is not told unasked, but for the name of the file in front, and that a step is over", async () => {
        world.focused = true;
        await meet();
        world.window.types("something");
        world.window.saves();
        await soon(() => expect(said("IDENTIFY")).toHaveLength(1));
        // Nobody knows yet whether Cortex is paused.
        expect(unasked()).toEqual([]);
        says("DAY_VIEW", DAY);
        await soon(() => expect(unasked()).toEqual([inFront("prior.ts")]));
        world.window.types("something more");
        world.window.saves();
        await soon(() => expect(unasked()).toEqual([inFront("prior.ts"), ["STEP", { what: "saved" }]]));
        world.focus(false);
        await soon(() => expect(unasked().at(-1)).toEqual(["IN_FRONT", {}]));
    });

    it("is not told while Cortex is paused, and then only how it is by now", async () => {
        world.focused = true;
        await meet();
        says("DAY_VIEW", DAY);
        await soon(() => expect(unasked()).toEqual([inFront("prior.ts")]));
        says("DAY_VIEW", { ...views.day.paused, rev: 2 });
        await soon(() => expect(seen().day?.rev).toBe(2));
        world.window.opens(path.join(folder, SHOWN), 3);
        world.window.types("something");
        world.window.saves();
        world.window.opens(path.join(folder, "prior.ts"), 7);
        await new Promise((resolve) => { setTimeout(resolve, 1_100); });
        expect(unasked()).toHaveLength(1);
        // It has forgotten what it was told before.
        says("DAY_VIEW", { ...views.day.quiet, rev: 3 });
        await soon(() => expect(unasked()).toEqual([inFront("prior.ts"), inFront("prior.ts")]));
    });

    it("is answered also when nothing could be found out", async () => {
        world.extensions.set("vscode.git", { activate: () => Promise.reject(new Error("Git is broken")) });
        await meet();
        says("WORKSPACE_REPORT", {}, { correlation_id: "question-1" });
        await soon(() => expect(said("WORKSPACE_REPORT")[0]).toMatchObject({ correlation_id: "question-1", payload: {} }));
    });
});

describe("everything", () => {
    const journals = (): string => path.join(folder, "storage", "journals");
    const written = (): string => readdirSync(journals()).map((file) => readFileSync(path.join(journals(), file), "utf8")).join("\n");
    /** The person wants it forgotten, and this is what the window answers. */
    async function forget(): Promise<unknown> {
        says("FORGET_EVERYTHING", {}, { correlation_id: "question-1" });
        await soon(() => expect(said("FORGET_EVERYTHING")).toHaveLength(1));
        expect(said("FORGET_EVERYTHING")[0]?.correlation_id).toBe("question-1");
        return said("FORGET_EVERYTHING")[0]?.payload;
    }
    beforeEach(async () => {
        // About other suggestions than those of today.
        all = new Memento({ "cortex.interventionTransactionJournal.v1": JSON.parse(JSON.stringify(firstRow).replaceAll("iv-", "old-")) as unknown });
        await meet();
        says("SETTINGS_SYNC", { execution_mode: "authorized", minimum_consent_revision: 3 });
        says("DAY_VIEW", { ...DAY, rev: 900 });
        orders("do");
        await soon(() => expect(reported()).toEqual(["apply succeeded"]));
    });

    it("can be forgotten of some days only, and nothing goes if nobody can tell which", async () => {
        const now = Date.now(), DAY_MS = 86_400_000, [mine = ""] = readdirSync(journals());
        const closed = path.join(journals(), "vscode_closed.1-0ld57a27..json");
        writeFileSync(closed, readFileSync(path.join(journals(), mine)));
        const asks = async (between: unknown, question: string): Promise<readonly unknown[]> => {
            says("FORGET_DAYS", { between }, { correlation_id: question });
            const answer = () => said("FORGET_DAYS").find(({ correlation_id: to }) => to === question);
            await soon(() => expect(answer()).toBeDefined());
            return [answer()?.payload, ...[mine, closed].map((file) => readFileSync(path.resolve(journals(), file), "utf8").includes(folder))];
        };
        expect(await asks([[now - 3 * DAY_MS, now - DAY_MS]], "one")).toEqual([{ forgotten: true }, true, true]);
        expect(await asks([["yesterday", "today"]], "two")).toEqual([{}, true, true]);
        expect(await asks([[now - 3 * DAY_MS, now - DAY_MS], [now - DAY_MS, now + DAY_MS]], "three")).toEqual([{ forgotten: true }, false, false]);
    });

    it("can be forgotten, also what windows did that are closed. Cortex then begins to tell anew", async () => {
        const closed = path.join(journals(), `vscode_closed.1-0ld57a27..json`), [mine = ""] = readdirSync(journals());
        writeFileSync(closed, readFileSync(path.join(journals(), mine)));
        expect(written()).toContain(folder);
        expect(await forget()).toEqual({ forgotten: true });
        expect(written()).not.toContain(folder);
        expect(readdirSync(journals())).toHaveLength(2);
        // Which window this is stays, and what Cortex may do here.
        expect([all.keys(), own.keys()]).toEqual([["cortex.allowed"], ["cortex.journal"]]);
        expect(world.log).toEqual([]);
        expect(said("IDENTIFY").map(({ payload }) => payload.client_instance_id)).toEqual([WINDOW, WINDOW]);
        // Its documents are counted from the beginning.
        says("DAY_VIEW", { ...views.day["nothing yet"], rev: 1 });
        await soon(() => expect(seen().day?.title).toBe(views.day["nothing yet"].title));
        // What stands stays, and is not shown a second time.
        orders("do");
        says("CONTEXT_REQUEST", {});
        await soon(() => expect(said("CONTEXT_RESPONSE")).toHaveLength(1));
        expect([reported(), world.window.looks]).toEqual([["apply succeeded"], IS_SHOWN]);
    });

    it("can be forgotten, and what is in front is said once more, because Cortex has forgotten it as well", async () => {
        const inFront = (): unknown[] => said("IN_FRONT").map(({ payload }) => payload);
        const file = { file: { repository: "", path: path.join(folder, SHOWN) } };
        world.focus(true);
        await soon(() => expect(inFront()).toEqual([{}, file]));
        await forget();
        await soon(() => expect(said("IDENTIFY")).toHaveLength(2));
        // It greets us at once, so nobody has seen that it was gone.
        says("DAY_VIEW", { ...DAY, rev: 1 });
        await soon(() => expect(inFront()).toEqual([{}, file, file]));
    });

    it("is not said to be forgotten if a part of it is still there", async () => {
        // A file nobody can write.
        mkdirSync(path.join(journals(), `vscode_closed.1-0ld57a27..json`));
        expect(await forget()).toEqual({ forgotten: false });
        expect(world.log.join("\n")).toContain("Not everything could be erased");
    });
});

describe("the app", () => {
    const isDown = async (): Promise<number> => {
        const { port } = door;
        await door.close();
        await start();
        await soon(() => expect(seen().standing).toBe("down"));
        return port;
    };

    it("is started by a press, and is there as soon as it can be heard", async () => {
        const port = await isDown();
        const hurry = vi.spyOn(Connection.prototype, "hurry");
        side.says({ type: "app" });
        expect(seen().standing).toBe("starting");
        // This Mac may know several copies. The one that was installed is meant.
        expect(mac.asked).toEqual(["/Applications/Cortex.app"]);
        expect(hurry).toHaveBeenCalledOnce();
        door = await Door.open(port);
        await soon(() => expect(door.types).toEqual(["AUTH", "AUTH_PROOF", "IDENTIFY"]));
        says("DAY_VIEW", DAY);
        await soon(() => expect(seen()).toMatchObject({ standing: "up", day: { title: DAY.title } }));
    });

    it("is found wherever else somebody has put it", async () => {
        await isDown();
        mac.opens = "-b com.cortex.daemon";
        side.says({ type: "app" });
        await soon(() => expect(mac.asked).toEqual(["/Applications/Cortex.app", "-b com.cortex.daemon"]));
        await new Promise((resolve) => { setTimeout(resolve, 60); });
        expect(seen().standing).toBe("starting");
    });

    it("can be got if it is not on this Mac", async () => {
        await isDown();
        mac.opens = "nothing";
        side.says({ type: "app" });
        await soon(() => expect(seen().standing).toBe("missing"));
        side.says({ type: "app" });
        await soon(() => expect(world.opened).toEqual([RELEASES]));
        expect(mac.asked).toHaveLength(2);
    });

    it("is not called missing while it can be heard", async () => {
        await meet();
        says("DAY_VIEW", DAY);
        await soon(() => expect(seen().day).not.toBeNull());
        mac.opens = "nothing";
        side.says({ type: "app" });
        await soon(() => expect(mac.asked).toHaveLength(2));
        await new Promise((resolve) => { setTimeout(resolve, 60); });
        expect(seen()).toMatchObject({ standing: "up", day: { title: DAY.title } });
    });
});

describe("the address", () => {
    it("is the usual one if Cortex cannot be at the one that somebody has set", async () => {
        world.settings.set("cortex.address", "ws://cortex.example.com:9473");
        mac.usual = door.address;
        await meet();
        expect(world.log.join("\n")).toContain("Cortex cannot be at ws://cortex.example.com:9473");
    });

    it("can be changed while the extension runs", async () => {
        await meet();
        world.set("editor.fontSize", 13);
        // The line is still the same one: what is asked on it is answered.
        door.send(door.guests[0], "WORKSPACE_REPORT", {}, { correlation_id: "after-the-font" });
        await soon(() => expect(door.said.at(-1)).toMatchObject({ type: "WORKSPACE_REPORT", correlation_id: "after-the-font" }));
        const other = await Door.open();
        world.set("cortex.address", other.address);
        await soon(() => expect(other.types).toEqual(["AUTH", "AUTH_PROOF", "IDENTIFY"]));
        expect(door.guests).toHaveLength(1);
        await soon(() => expect(door.guests[0]?.readyState).toBe(3));
        stop();
        await other.close();
    });
});

it("leaves nothing behind when it stops", async () => {
    await meet();
    stop();
    await soon(() => expect(door.guests[0]?.readyState).toBe(3));
    const { tabsChanged, groupsChanged, renaming, saving, saved } = world.window;
    const everything = [
        world.settingsChanged, world.focusChanged, tabsChanged, groupsChanged, renaming, saving, saved, world.taskEnded, world.commandEnded, world.debugEnded,
    ];
    expect(everything.filter(({ heard }) => heard > 0)).toEqual([]);
    expect([world.views.size, world.statusBar[0]?.gone]).toEqual([0, true]);
    await new Promise((resolve) => { setTimeout(resolve, 1_200); });
    expect(door.guests).toHaveLength(1);
});
