/** What this window tells Cortex by itself: which file is in front, and when a step of the work is over. */
import { mkdirSync, mkdtempSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { InFront } from "@shared/generated/cortex_schemas";
import { Steps } from "../src/workspace/steps";
import { Whereabouts } from "../src/workspace/whereabouts";
import { installGit, repository } from "./editor/git";
import { TabInputNotebook, TabInputText, TabInputTextDiff, TextDocumentSaveReason, Uri } from "./editor/shapes";
import { newWorld, type World } from "./editor/vscode";
import { soon } from "./soon";

const NAME = "github.com/somebody/parser";

let outside: string;
let root: string;
let world: World;
const at = (name: string): string => path.join(root, name);

beforeEach(() => {
    outside = realpathSync(mkdtempSync(path.join(tmpdir(), "cortex-unasked-")));
    root = path.join(outside, "work");
    mkdirSync(path.join(root, "src"), { recursive: true });
    for (const name of ["src/parser.ts", "notes.md", "page.ipynb"]) writeFileSync(at(name), "a line\n".repeat(99));
    writeFileSync(path.join(outside, "elsewhere.ts"), "a line\n");
    world = newWorld();
    world.folders = [root];
    installGit(world, [repository(root, { remotes: { origin: `https://somebody:secret@${NAME}.git` } })]);
});
afterEach(() => {
    vi.useRealTimers();
    rmSync(outside, { recursive: true, force: true });
});

describe("the file in front", () => {
    let told: InFront[];
    let whereabouts: Whereabouts;
    const start = (): void => { whereabouts = new Whereabouts({ is: (front) => told.push(front) }); };
    const last = (): InFront | undefined => told.at(-1);
    const parser = { file: { repository: NAME, path: "src/parser.ts" } }, notes = { file: { repository: NAME, path: "notes.md" } };
    beforeEach(() => {
        told = [];
        world.focused = true;
        world.window.opens(at("src/parser.ts"), 88);
        start();
    });
    afterEach(() => whereabouts.dispose());

    it("is known from the start, by its repository and its path in there, and by nothing else", async () => {
        await soon(() => expect(told).toEqual([parser]));
    });

    it("is told whenever it is another one, however somebody gets there", async () => {
        world.window.opens(at("notes.md"));
        await soon(() => expect(last()).toEqual(notes));
        world.window.closes("notes.md");
        await soon(() => expect(last()).toEqual(parser));
        world.window.opens(at("notes.md"), 1, { beside: true });
        await soon(() => expect(last()).toEqual(notes));
    });

    it("is not told again while somebody works in it", async () => {
        await soon(() => expect(told).toHaveLength(1));
        world.window.movesTo(12);
        world.window.types("something");
        world.window.saves();
        world.window.tabsChanged.fire({});
        world.focusChanged.fire({ focused: true });
        await new Promise((resolve) => { setTimeout(resolve, 50); });
        expect(told).toEqual([parser]);
    });

    it("is none while the window is behind another one", async () => {
        world.focus(false);
        await soon(() => expect(last()).toEqual({}));
        world.window.opens(at("notes.md"));
        world.focus(true);
        await soon(() => expect(last()).toEqual(notes));
        // While it was away, nothing was told.
        expect(told.filter(({ file }) => file).length).toBeLessThanOrEqual(2);
    });

    it.each<[string, () => void]>([
        ["a preview", () => world.window.opensSomethingElse("preview")],
        ["a file from a server", () => world.window.opens(at("notes.md"), 1, { scheme: "vscode-remote" })],
        ["nothing", () => world.window.closesGroup()],
        ["a file with a path longer than Cortex takes", () => {
            const deep = path.join(outside, ...Array.from({ length: 6 }, () => "d".repeat(200)));
            world.window.opensSomethingElse("deep", new TabInputNotebook(Uri.file(`${deep}/page.ipynb`)));
        }],
        ["something before VS Code knows its tabs", () => { world.window.isKnown = false; world.window.groupsChanged.fire({}); }],
    ])("is none if it is %s", async (_what, happens) => {
        await soon(() => expect(told).toHaveLength(1));
        happens();
        await soon(() => expect(last()).toEqual({}));
    });

    it("can be a text that was never saved, if the person allows that", async () => {
        const untitled = { file: { repository: "", path: "Untitled-1" } }, tab = () => new TabInputText(Uri.from({ scheme: "untitled", path: "Untitled-1" }));
        await soon(() => expect(told).toHaveLength(1));
        world.window.opensSomethingElse("a new text", tab());
        await soon(() => expect(last()).toEqual({}));
        world.set("cortex.shareUntitledDocuments", true);
        world.window.opensSomethingElse("another new text", tab());
        await soon(() => expect(last()).toEqual(untitled));
    });

    it.each<[string, () => object, object]>([
        ["a notebook", () => new TabInputNotebook(Uri.file(at("page.ipynb"))), { file: { repository: NAME, path: "page.ipynb" } }],
        ["the newer one of two that are compared", () => new TabInputTextDiff(Uri.from({ scheme: "git", path: at("notes.md") }), Uri.file(at("notes.md"))), notes],
    ])("can be %s", async (_what, input, expected) => {
        world.window.opensSomethingElse("another tab", input());
        await soon(() => expect(last()).toEqual(expected));
    });

    it("has its whole path if it belongs to no repository that has a name", async () => {
        world.window.opens(path.join(outside, "elsewhere.ts"));
        await soon(() => expect(last()).toEqual({ file: { repository: "", path: path.join(outside, "elsewhere.ts") } }));
        installGit(world, [repository(root)]);
        world.window.opens(at("notes.md"));
        await soon(() => expect(last()).toEqual({ file: { repository: "", path: at("notes.md") } }));
        world.extensions.set("vscode.git", { activate: () => Promise.reject(new Error("Git is broken")) });
        world.window.opens(at("src/parser.ts"));
        await soon(() => expect(last()).toEqual({ file: { repository: "", path: at("src/parser.ts") } }));
    });

    it("gets the name of its repository later, if Git was still looking around in the window", async () => {
        whereabouts.dispose();
        // Whoever has stopped tells nothing more, although it was looking.
        await new Promise((resolve) => { setTimeout(resolve, 50); });
        expect(told).toEqual([]);
        const git = installGit(world, [repository(root, { remotes: { origin: `https://${NAME}` } })], { ready: false });
        vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
        start();
        await vi.advanceTimersByTimeAsync(3_000);
        vi.useRealTimers();
        await soon(() => expect(told).toEqual([{ file: { repository: "", path: at("src/parser.ts") } }]));
        git.finish();
        world.window.tabsChanged.fire({});
        await soon(() => expect(last()).toEqual(parser));
    });

    it("is the one they are at now, though it took longer to find out about it than about the next", async () => {
        await soon(() => expect(told).toHaveLength(1));
        const answers: (() => void)[] = [], git = world.extensions.get("vscode.git") as { activate(): Promise<unknown> };
        world.extensions.set("vscode.git", { activate: () => new Promise((resolve) => { answers.push(() => { void git.activate().then(resolve); }); }) });
        world.window.opens(at("notes.md"));
        world.window.opens(at("src/parser.ts"));
        await soon(() => expect(answers).toHaveLength(2));
        answers[1]?.();
        await soon(() => expect(told).toHaveLength(2));
        answers[0]?.();
        await new Promise((resolve) => { setTimeout(resolve, 50); });
        expect(told).toEqual([parser, parser]);
    });
});

describe("a step of the work", () => {
    let told: string[];
    let steps: Steps;
    let hears: boolean;
    beforeEach(() => {
        vi.useFakeTimers({ toFake: ["performance"], now: 0 });
        [told, hears] = [[], true];
        world.focused = true;
        world.window.opens(at("src/parser.ts"), 88);
        steps = new Steps((step) => {
            if (hears) told.push(JSON.stringify(step));
            return hears;
        });
    });
    afterEach(() => steps.dispose());
    const task = (exitCode: number | undefined): void => world.taskEnded.fire({ exitCode });
    const shell = (exitCode: number | undefined): void => world.commandEnded.fire({ exitCode });

    it.each<[string, () => void, string[]]>([
        ["somebody has saved a file", () => world.window.saves(), ["saved"]],
        ["VS Code has saved it by itself", () => world.window.saves(TextDocumentSaveReason.AfterDelay), []],
        ["VS Code has saved it because they went elsewhere", () => world.window.saves(TextDocumentSaveReason.FocusOut), []],
        ["they have saved a file that is not in this workspace", () => { world.window.opens(path.join(outside, "elsewhere.ts")); world.window.saves(); }, []],
        ["a task went well", () => task(0), ["ended"]],
        ["a task did not", () => task(2), ["failed"]],
        ["a task was stopped", () => task(undefined), []],
        ["a command went well", () => shell(0), ["ended"]],
        ["a command did not", () => shell(127), ["failed"]],
        ["nobody can tell how a command went", () => shell(undefined), []],
        ["a debug session is over", () => world.debugEnded.fire({}), ["ended"]],
        ["only a part of one is over", () => world.debugEnded.fire({ parentSession: {} }), []],
    ])("is told in one word if %s", (_what, happens, words) => {
        happens();
        expect(told).toEqual(words.map((what) => JSON.stringify({ what })));
    });

    it("is not told if the window is behind another one", () => {
        world.focus(false);
        world.window.saves();
        shell(0);
        expect(told).toEqual([]);
    });

    it("is told once a second at most, and never later", () => {
        world.window.saves();
        vi.advanceTimersByTime(999);
        task(1);
        vi.advanceTimersByTime(5_000);
        expect(told).toHaveLength(1);
        task(1);
        expect(told).toHaveLength(2);
    });

    it("does not keep the next one from being told if nobody has heard it", () => {
        hears = false;
        world.window.saves();
        hears = true;
        task(1);
        expect(told).toEqual([JSON.stringify({ what: "failed" })]);
    });

    it("is not followed any more once the extension has stopped", () => {
        steps.dispose();
        const { saving, saved } = world.window;
        expect([saving, saved, world.taskEnded, world.commandEnded, world.debugEnded].map(({ heard }) => heard)).toEqual([0, 0, 0, 0, 0]);
    });
});
