import { mkdirSync, mkdtempSync, realpathSync, rmSync, symlinkSync, unlinkSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Inverse } from "@countermand/journal";
import type { ManifestAction } from "@shared/generated/cortex_schemas";
import { editorEffects } from "../src/participant/effects";
import { carryOn, resume, step } from "./editor/acts";
import { installGit, repository } from "./editor/git";
import { Uri } from "./editor/shapes";
import { newWorld, type World } from "./editor/vscode";
import { EditorWindow } from "./editor/window";

let troubles: string[];
const effects = editorEffects((error) => troubles.push(String(error)));

let outside: string;
let root: string;
let world: World;
let editor: EditorWindow;
const file = (name: string): string => path.join(root, name);

beforeEach(() => {
    outside = realpathSync(mkdtempSync(path.join(tmpdir(), "cortex-effects-")));
    root = path.join(outside, "work");
    mkdirSync(path.join(root, "src"), { recursive: true });
    for (const name of ["draft.ts", "parser.ts", "notes.ts", "src/deep.ts"]) writeFileSync(file(name), "line\n".repeat(99));
    writeFileSync(file("short.ts"), "one\ntwo\nthree");
    writeFileSync(file("picture.png"), "\0\0");
    writeFileSync(path.join(outside, "secret.ts"), "not yours\n");
    troubles = [];
    world = newWorld();
    world.folders = [root];
    editor = world.window;
});
afterEach(() => {
    vi.useRealTimers();
    rmSync(outside, { recursive: true, force: true });
});

/** Do it, and return what is remembered about it. */
async function make(act: ManifestAction): Promise<Inverse> {
    const ready = await effects.prepare(act);
    if (ready.kind !== "ready") throw new Error(`${ready.kind}: ${ready.detail}`);
    let inverse = ready.inverse;
    const made = await effects.make(act, inverse, (better) => { inverse = better; return Promise.resolve(); });
    // Whoever reads it counts from one.
    const { file: shown, line } = inverse as { readonly file: string; readonly line: number };
    expect(made).toEqual({ kind: "made", detail: `VS Code shows ${path.basename(shown)}, line ${line + 1}`, seen: { line } });
    // It goes through the journal's file, and comes back as plain data.
    return JSON.parse(JSON.stringify(inverse)) as Inverse;
}

describe("showing a file", () => {
    it("opens it beside what is there, at the line, for good", async () => {
        editor.opens(file("draft.ts"), 7);
        await make(resume(file("parser.ts"), 88));
        expect(editor.looks).toBe("draft.ts [parser.ts:88]");
        expect(editor.activeTextEditor).toMatchObject({ selection: { anchor: { line: 87, character: 0 }, active: { line: 87, character: 0 } } });
    });

    it("does not take the place of a preview", async () => {
        editor.opens(file("draft.ts"), 7, { preview: true });
        await make(resume(file("parser.ts"), 88));
        expect(editor.looks).toBe("draft.ts? [parser.ts:88]");
    });

    it("uses the tab the file has, wherever that is", async () => {
        editor.opens(file("parser.ts"), 1);
        editor.opens(file("draft.ts"), 7, { beside: true });
        await make(resume(file("parser.ts"), 88));
        expect(editor.looks).toBe("[parser.ts:88] | (draft.ts:7)");
    });

    it("begins at the top if no line is named, and takes a colon in a name for what it is", async () => {
        writeFileSync(file("odd:9.ts"), "line\n".repeat(20));
        await make(step("resume_last_active_file", { target: file("parser.ts") }));
        await make(resume(file("odd:9.ts"), 4));
        expect(editor.looks).toBe("parser.ts [odd:9.ts:4]");
        editor.closes("odd:9.ts");
        expect(editor.looks).toBe("[parser.ts:1]");
    });

    it("works in a window with nothing in it", async () => {
        await make(resume(file("parser.ts"), 88));
        expect(editor.looks).toBe("[parser.ts:88]");
    });

    it("stops at the end if the file is shorter here", async () => {
        const inverse = await make(resume(file("short.ts"), 88));
        expect(editor.looks).toBe("[short.ts:3]");
        expect(inverse.line).toBe(2);
    });

    it.each([0, -4])("begins at the first line, though it was asked for line %i", async (line) => {
        installGit(world, [repository(root, { remotes: { origin: "https://github.com/somebody/parser" } })]);
        await make(carryOn("github.com/somebody/parser", "parser.ts", line));
        expect(editor.looks).toBe("[parser.ts:1]");
    });

    it("opens the file on this Mac, though the same path of a server or of an earlier version is open", async () => {
        for (const scheme of ["vscode-remote", "git"]) editor.opens(file("parser.ts"), 5, { scheme });
        const inverse = await make(resume(file("parser.ts"), 88));
        expect([inverse.opened, editor.looks]).toEqual([true, "parser.ts parser.ts [parser.ts:88]"]);
        expect(await effects.undo(inverse, true)).toMatchObject({ kind: "undone" });
        expect(editor.looks).toBe("parser.ts [parser.ts:5]");
    });

    it("opens a link under its own name, where the window has it open", async () => {
        symlinkSync(file("src/deep.ts"), file("link.ts"));
        editor.opens(file("link.ts"), 3);
        editor.opens(file("draft.ts"), 7);
        const inverse = await make(resume(file("link.ts"), 88));
        expect([inverse.opened, editor.looks]).toEqual([false, "[link.ts:88] draft.ts"]);
    });

    it("spells a file as it is on the disk, however it was asked for", async () => {
        const asked = file("PARSER.ts");
        const answer = await effects.prepare(resume(asked, 88));
        // Only where the disk takes both for the same.
        expect(answer).toMatchObject(process.platform === "darwin" ? { kind: "ready", inverse: { file: file("parser.ts") } } : { code: "not_there" });
    });

    it("does nothing if it is there already", async () => {
        editor.opens(file("parser.ts"), 88);
        expect(await effects.prepare(resume(file("parser.ts"), 88))).toEqual({ kind: "already", detail: "You were there already", seen: { line: 87 } });
    });

    it("only looks while it prepares", async () => {
        editor.opens(file("draft.ts"), 7);
        await effects.prepare(resume(file("parser.ts"), 88));
        expect([editor.looks, editor.log]).toEqual(["[draft.ts:7]", []]);
    });

    it("says what is not possible, in a sentence without a path", async () => {
        editor.opens(file("draft.ts"));
        symlinkSync(path.join(outside, "secret.ts"), file("link.ts"));
        const answers = await Promise.all([
            resume(file("lost.ts"), 1), resume(file("src"), 1), resume(path.join(outside, "secret.ts"), 1), resume(file("link.ts"), 1),
            resume(file("../secret.ts"), 1), resume("parser.ts", 1), resume(file("picture.png"), 1),
        ].map((act) => effects.prepare(act)));
        expect(answers.map((answer) => "code" in answer && [answer.kind, answer.code, answer.detail])).toEqual([
            ["refused", "not_there", "VS Code could not find lost.ts"],
            ["refused", "not_there", "VS Code could not find src"],
            ["refused", "not_open_here", "VS Code does not have the folder of secret.ts open"],
            ["refused", "outside", "link.ts lies outside the folder that is open in VS Code"],
            ["refused", "not_open_here", "VS Code does not have the folder of secret.ts open"],
            ["refused", "not_open_here", "VS Code does not have the folder of parser.ts open"],
            ["refused", "not_text", "VS Code cannot show picture.png as text"],
        ]);
    });

    it("refuses what it could not take back", async () => {
        editor.opens(file("parser.ts"), 3);
        editor.opensSomethingElse("preview of a page");
        expect(await effects.prepare(resume(file("parser.ts"), 88))).toEqual({
            kind: "refused", code: "no_way_back", detail: "VS Code has parser.ts open already, and could not return to what is in front of you",
        });
        // A new tab can always be closed again.
        await make(resume(file("notes.ts"), 2));
    });

    it("tells apart that nothing happened, and that nobody knows", async () => {
        const act = resume(file("parser.ts"), 88);
        const ready = await effects.prepare(act);
        const inverse = "inverse" in ready ? ready.inverse : {};
        const amended: Inverse[] = [];
        const amend = (better: Inverse) => { amended.push(better); return Promise.resolve(); };
        editor.failures = 1;
        expect(await effects.make(act, inverse, amend)).toEqual({ kind: "unmade", code: "not_shown", detail: "VS Code did not open parser.ts" });
        editor.afterwards = () => Promise.reject(new Error("the window went away"));
        expect(await effects.make(act, inverse, amend)).toEqual({ kind: "unsure", code: "interrupted", detail: "VS Code stopped while it was opening parser.ts" });
        editor.afterwards = () => Promise.resolve();
        expect(troubles).toEqual(["Error: the window is busy", "Error: the window went away"]);
        editor.drift = 4;
        expect(await effects.make(act, inverse, amend)).toEqual({ kind: "unsure", code: "elsewhere", detail: "VS Code stopped at another line of parser.ts" });
        expect(amended).toEqual([{ ...inverse, line: 91 }]);
    });
});

describe("a file of a repository", () => {
    const NAME = "github.com/somebody/parser";

    it("is found by the name of the repository, wherever it lies", async () => {
        installGit(world, [repository(outside, { remotes: { origin: "https://github.com/else/where" } }), repository(root, { remotes: { origin: "git@github.com:Somebody/Parser.git" } })]);
        await make(carryOn("GitHub.com/somebody/PARSER", "src/deep.ts", 12));
        expect(editor.looks).toBe("[deep.ts:12]");
    });

    it.each<[string, string[]]>([["no folder is open", []], ["a folder is gone that is still open in the window", ["/gone/for/good"]]])("is found also if %s", async (_what, folders) => {
        installGit(world, [repository(root, { remotes: { origin: `https://${NAME}.git` } })]);
        world.folders = folders;
        await make(carryOn(NAME, "src/deep.ts", 12));
        expect(editor.looks).toBe("[deep.ts:12]");
    });

    it.each([
        ["src/deep.ts", "github.com/somebody/else", "not_open_here"],
        ["src/lost.ts", NAME, "not_there"],
        ["../secret.ts", NAME, "outside"],
        ["src/../../secret.ts", NAME, "outside"],
        ["..", NAME, "outside"],
        ["", NAME, "outside"],
        [".", NAME, "outside"],
        ["src", NAME, "not_there"],
    ])("%j in %s: %s", async (relative, name, code) => {
        installGit(world, [repository(root, { remotes: { origin: `https://${NAME}.git` } })]);
        expect(await effects.prepare(carryOn(name, relative, 1))).toMatchObject({ kind: "refused", code });
        expect(editor.log).toEqual([]);
    });

    it("never leaves the repository through a link, nor by an absolute path", async () => {
        installGit(world, [repository(root, { remotes: { origin: `https://${NAME}.git` } })]);
        symlinkSync(outside, file("up"));
        expect(await effects.prepare(carryOn(NAME, "up/secret.ts", 1))).toMatchObject({ code: "outside" });
        expect(await effects.prepare(carryOn(NAME, path.join(outside, "secret.ts"), 1))).toMatchObject({ code: "not_there" });
    });

    it("is opened under the path the window knows, if its folder was opened through a link", async () => {
        const link = path.join(outside, "link");
        symlinkSync(root, link);
        world.folders = [link];
        editor.opens(path.join(link, "parser.ts"), 1);
        editor.opens(path.join(link, "draft.ts"), 7);
        // Git itself knows only the real path.
        installGit(world, [repository(root, { remotes: { origin: `https://${NAME}.git` } })]);
        await make(carryOn(NAME, "parser.ts", 88));
        expect(editor.looks).toBe("[parser.ts:88] draft.ts");
    });

    it("may be in the second folder with that repository", async () => {
        const second = path.join(outside, "second");
        mkdirSync(second);
        writeFileSync(path.join(second, "only-here.ts"), "a\nb\n");
        const remotes = { origin: `https://${NAME}.git` };
        installGit(world, [repository(root, { remotes }), repository(second, { remotes })]);
        await make(carryOn(NAME, "only-here.ts", 2));
        expect(editor.looks).toBe("[only-here.ts:2]");
    });

    it.each([[1, "a.ts", 1], [NAME, 2, 1], [NAME, "a.ts", "1"], [NAME, "a.ts", 1.5], [NAME, "a.ts", null]])(
        "is not guessed from %j, %j, %j", async (name, where, line) => {
            expect(await effects.prepare(carryOn(name, where, line))).toMatchObject({ kind: "refused", code: "cannot_prepare" });
            expect(troubles.join()).toContain("does not name a file");
        });

    it("is only shown if exactly that was suggested", async () => {
        expect(await effects.prepare(step("open_workspace_file", { action_id: "another" }))).toMatchObject({ kind: "refused", code: "cannot_prepare" });
        expect(troubles.join()).toContain("not the one that was suggested");
    });

    it("may be reached through a link inside of it, in a folder that was opened through another one", async () => {
        const link = path.join(outside, "link");
        symlinkSync(root, link);
        symlinkSync(file("src/deep.ts"), file("short-way.ts"));
        world.folders = [path.join(link, "src"), link];
        installGit(world, [repository(root, { remotes: { origin: `https://${NAME}.git` } })]);
        await make(carryOn(NAME, "short-way.ts", 3));
        await make(carryOn(NAME, "src/deep.ts", 4));
        const [group] = editor.tabGroups.all as readonly { readonly tabs: readonly { readonly input: { readonly uri: Uri } }[] }[];
        expect(group?.tabs.map(({ input }) => input.uri.path)).toEqual([path.join(link, "short-way.ts"), path.join(link, "src", "deep.ts")]);
    });

    it("cannot be found without Git", async () => {
        expect(await effects.prepare(carryOn(NAME, "parser.ts", 1))).toEqual({ kind: "refused", code: "not_open_here", detail: "VS Code does not have that repository open" });
        installGit(world, [repository(root, { remotes: { origin: `https://${NAME}.git` } })], { enabled: false });
        expect(await effects.prepare(carryOn(NAME, "parser.ts", 1))).toMatchObject({ code: "not_open_here" });
    });
});

describe("taking it back", () => {
    it("closes the file, and is back where the person was", async () => {
        editor.opens(file("notes.ts"), 5);
        editor.opens(file("draft.ts"), 7);
        const inverse = await make(resume(file("parser.ts"), 88));
        expect(await effects.undo(inverse, true)).toMatchObject({ kind: "undone" });
        expect(editor.looks).toBe("notes.ts [draft.ts:7]");
    });

    it("is back there whichever tab the editor would choose by itself", async () => {
        editor.takesNeighbour = true;
        editor.opens(file("draft.ts"), 7);
        editor.opens(file("notes.ts"), 3);
        editor.opens(file("draft.ts"), 7);
        const inverse = await make(resume(file("parser.ts"), 88));
        expect(await effects.undo(inverse, true)).toMatchObject({ kind: "undone" });
        expect(editor.looks).toBe("[draft.ts:7] notes.ts");
    });

    it("leaves a preview a preview", async () => {
        editor.opens(file("draft.ts"), 7, { preview: true });
        await effects.undo(await make(resume(file("parser.ts"), 88)), true);
        expect(editor.looks).toBe("[draft.ts:7]?");
    });

    it("goes back to the selection in the same file", async () => {
        editor.opens(file("parser.ts"), 3);
        editor.selects([2, 1], [3, 4]);
        const inverse = await make(resume(file("parser.ts"), 88));
        expect(editor.looks).toBe("[parser.ts:88]");
        expect(await effects.undo(inverse, true)).toMatchObject({ kind: "undone" });
        expect(editor.looks).toBe("[parser.ts:4]");
        expect(editor.activeTextEditor).toMatchObject({ selection: { anchor: { line: 2, character: 1 }, active: { line: 3, character: 4 } } });
    });

    it("only goes back if the file was open before", async () => {
        editor.opens(file("parser.ts"), 3);
        editor.opens(file("draft.ts"), 7);
        await effects.undo(await make(resume(file("parser.ts"), 88)), true);
        expect(editor.looks).toBe("parser.ts [draft.ts:7]");
    });

    it("returns to something that is no text by closing the file", async () => {
        editor.opens(file("notes.ts"), 5);
        editor.opensSomethingElse("preview of a page");
        await effects.undo(await make(resume(file("parser.ts"), 88)), true);
        expect(editor.looks).toBe("notes.ts [preview of a page:1]");
    });

    it("leaves a window as empty as it was", async () => {
        await effects.undo(await make(resume(file("parser.ts"), 88)), true);
        expect(editor.looks).toBe("");
    });

    it.each<[string, () => void, string]>([
        ["another file", () => editor.opens(file("notes.ts"), 5), "draft.ts [notes.ts:5]"],
        ["something that is no text", () => editor.opensSomethingElse("preview of a page"), "draft.ts [preview of a page:1]"],
    ])("closes it quietly if the person has gone on to %s, whoever asks", async (_what, goes, after) => {
        for (const asked of [true, false]) {
            world.window = editor = new EditorWindow();
            editor.opens(file("draft.ts"), 7);
            const inverse = await make(resume(file("parser.ts"), 88));
            goes();
            expect(await effects.undo(inverse, asked)).toEqual({ kind: "undone", detail: "VS Code closed parser.ts again", seen: null });
            expect(editor.looks).toBe(after);
        }
    });

    it("keeps a place the person has moved to in the earlier file", async () => {
        editor.opens(file("draft.ts"), 7);
        const inverse = await make(resume(file("parser.ts"), 88));
        editor.opens(file("draft.ts"), 30);
        editor.opens(file("parser.ts"), 88);
        await effects.undo(inverse, true);
        expect(editor.looks).toBe("[draft.ts:30]");
    });

    it("does not open the earlier file again if the person has closed it", async () => {
        editor.opens(file("notes.ts"), 5);
        editor.opens(file("draft.ts"), 7);
        const inverse = await make(resume(file("parser.ts"), 88));
        editor.closes("draft.ts");
        expect(await effects.undo(inverse, true)).toMatchObject({ kind: "undone" });
        expect(editor.looks).toBe("[notes.ts:5]");
    });

    it("is not confused by a cursor in the output below", async () => {
        editor.opens(file("draft.ts"), 7);
        editor.elsewhere = { uri: Uri.parse("output:tasks"), text: "" };
        const inverse = await make(resume(file("parser.ts"), 88));
        expect(await effects.undo(inverse, true)).toMatchObject({ kind: "undone" });
        expect(editor.looks).toBe("[draft.ts:7]");
    });

    it("leaves the keyboard where it is", async () => {
        const inverse = await make(resume(file("parser.ts"), 88));
        editor.log.length = 0;
        await effects.undo(inverse, true);
        expect(editor.log).toEqual(["close parser.ts"]);
    });

    it("says so if it did not work, and can be asked again", async () => {
        editor.opens(file("draft.ts"), 7);
        const inverse = await make(resume(file("parser.ts"), 88));
        vi.spyOn(editor, "close").mockResolvedValueOnce(false);
        expect(await effects.undo(inverse, true)).toEqual({ kind: "stuck", code: "still_open", detail: "VS Code did not close parser.ts" });
        expect(await effects.undo(inverse, true)).toMatchObject({ kind: "undone" });
    });

    it("is done as well if the person closes it at that very moment", async () => {
        editor.opens(file("draft.ts"), 7);
        const inverse = await make(resume(file("parser.ts"), 88));
        editor.afterwards = () => { editor.closes("parser.ts"); return Promise.resolve(); };
        expect(await effects.undo(inverse, true)).toMatchObject({ kind: "undone" });
        expect([editor.looks, troubles]).toEqual(["[draft.ts:7]", []]);
    });

    it("says so if it did not get back to the line in the same file, and can be asked again", async () => {
        editor.opens(file("parser.ts"), 3);
        const inverse = await make(resume(file("parser.ts"), 88));
        editor.drift = 4;
        expect(await effects.undo(inverse, true)).toEqual({ kind: "stuck", code: "not_back", detail: "VS Code did not go back" });
        editor.drift = 0;
        expect(await effects.undo(inverse, true)).toMatchObject({ kind: "undone" });
        expect(editor.looks).toBe("[parser.ts:3]");
    });

    it("tells what went wrong in words without a path, and leaves the rest to the log", async () => {
        editor.opens(file("draft.ts"), 7);
        const inverse = await make(resume(file("parser.ts"), 88));
        // So VS Code itself says it, when the person clicks at that very moment.
        const words = `Could NOT open editor for "file://${file("draft.ts")}" because another editor opened in the meantime.`;
        editor.afterwards = () => Promise.reject(new Error(words));
        const answer = await effects.undo(inverse, true);
        expect(answer).toEqual({ kind: "stuck", code: "interrupted", detail: "VS Code was interrupted while it was going back" });
        expect(troubles).toEqual([`Error: ${words}`]);
    });
});

describe("what the person has done since", () => {
    let inverse: Inverse;
    beforeEach(async () => {
        editor.opens(file("draft.ts"), 7);
        inverse = await make(resume(file("parser.ts"), 88));
    });
    /** Another program writes the file, or it is written later than now. */
    const written = (): void => {
        const later = new Date(Date.now() + 5_000);
        utimesSync(file("parser.ts"), later, later);
    };

    it.each<[string, () => void, string]>([
        ["they have typed in it", () => editor.types("x"), "You have worked on it"],
        ["they have typed in it and gone elsewhere", () => { editor.types("x"); editor.opens(file("notes.ts")); }, "You have worked on it"],
        ["they have typed in it and saved", () => { editor.types("x"); editor.saves(); }, "It has changed since"],
        // Nobody can tell this from the one before, so nobody claims that it was the person.
        ["another program has written it", written, "It has changed since"],
        ["it was deleted", () => unlinkSync(file("parser.ts")), "It is no longer on the disk"],
        ["they have pinned it", () => editor.pins(), "You have pinned it"],
        ["they have opened it a second time", () => editor.opens(file("parser.ts"), 88, { beside: true }), "You have opened it a second time"],
    ])("counts if %s: it stays, whoever asks", async (_what, does, detail) => {
        does();
        const before = editor.looks;
        editor.log.length = 0;
        for (const asked of [true, false]) expect(await effects.undo(inverse, asked)).toEqual({ kind: "left", detail, seen: null });
        expect([editor.looks, editor.log]).toEqual([before, []]);
    });

    it.each<[string, () => void, string]>([
        ["they have read on in it", () => editor.movesTo(40), "[draft.ts:7]"],
        ["they have scrolled through it", () => editor.scrollsTo(60), "[draft.ts:7]"],
        ["they have moved it aside to read it", () => editor.drags(), "[draft.ts:7]"],
        ["they have it beside something else", () => { editor.movesTo(40); editor.opens(file("notes.ts"), 5, { beside: true }); }, "(draft.ts:7) | [notes.ts:5]"],
    ])("does not matter if %s and ask for the way back, but it does if nobody has just asked", async (_what, does, after) => {
        does();
        const before = editor.looks;
        vi.useFakeTimers({ toFake: ["Date"], now: Date.now() + 20_000 });
        expect(await effects.undo(inverse, false)).toMatchObject({ kind: "left", detail: "The file was in use and stays" });
        expect(editor.looks).toBe(before);
        expect(await effects.undo(inverse, true)).toMatchObject({ kind: "undone" });
        expect(editor.looks).toBe(after);
    });

    it("does not matter if they have long gone on to another file: nobody is using what lies behind it", async () => {
        editor.movesTo(40);
        editor.opens(file("notes.ts"), 5);
        vi.useFakeTimers({ toFake: ["Date"], now: Date.now() + 3_600_000 });
        expect(await effects.undo(inverse, false)).toMatchObject({ kind: "undone" });
        expect(editor.looks).toBe("draft.ts [notes.ts:5]");
    });

    it("counts at once if they read on where nobody asked", async () => {
        editor.movesTo(40);
        expect(await effects.undo(inverse, false)).toMatchObject({ kind: "left", detail: "You have moved on in it" });
        expect(editor.looks).toBe("draft.ts [parser.ts:40]");
    });

    it("leaves nothing to do if they have closed it", async () => {
        editor.closes("parser.ts");
        expect(await effects.undo(inverse, true)).toEqual({ kind: "gone", detail: "It was closed already", seen: null });
        expect(editor.looks).toBe("[draft.ts:7]");
    });

    it("does not matter if nobody asked, as long as it has only just been opened", async () => {
        vi.useFakeTimers({ toFake: ["Date"], now: Date.now() + 9_000 });
        const soon = { ...inverse };
        vi.setSystemTime(Date.now() + 2_000);
        expect(await effects.undo(soon, false)).toMatchObject({ kind: "left" });
        expect(editor.looks).toBe("draft.ts [parser.ts:88]");
        vi.setSystemTime(Date.now() - 2_000);
        expect(await effects.undo(soon, false)).toMatchObject({ kind: "undone" });
        expect(editor.looks).toBe("[draft.ts:7]");
    });

    describe("in a file that was open before", () => {
        let other: Inverse;
        beforeEach(async () => {
            editor.opens(file("notes.ts"), 5);
            editor.opens(file("draft.ts"), 7);
            other = await make(resume(file("notes.ts"), 60));
        });

        it("does not matter either if they ask, wherever they have read on to", async () => {
            editor.movesTo(75);
            expect(await effects.undo(other, false)).toMatchObject({ kind: "left" });
            expect(await effects.undo(other, true)).toMatchObject({ kind: "undone" });
            expect(editor.looks).toContain("[draft.ts:7]");
        });

        it.each<[string, () => void]>([
            ["another file", () => editor.opens(file("parser.ts"), 88)], ["something that is no text", () => editor.opensSomethingElse("preview of a page")],
        ])("counts if they have gone on to %s: there is nothing to go back from", async (_what, goes) => {
            goes();
            const before = editor.looks;
            expect(await effects.undo(other, true)).toEqual({ kind: "gone", detail: "You had moved on already", seen: null });
            expect(editor.looks).toBe(before);
        });

        it("does not matter if they have written in it or pinned it, for nothing is closed", async () => {
            editor.types("x");
            editor.pins();
            expect(await effects.undo(other, true)).toEqual({ kind: "undone", detail: "VS Code is back where you were", seen: null });
            expect(editor.looks).toContain("[draft.ts:7]");
        });

        it("may have cut off the way back", async () => {
            editor.closes("draft.ts");
            expect(await effects.undo(other, true)).toMatchObject({ kind: "left", detail: "The place you came from is closed" });
            expect(editor.looks).toContain("[notes.ts:60]");
        });
    });
});

describe("if VS Code breaks off in the middle", () => {
    const story = "the window went away";

    it("says how far it was, in words of its own, and leaves the rest to the log", async () => {
        editor.opens(file("draft.ts"), 7);
        const act = resume(file("parser.ts"), 88), ready = await effects.prepare(act), inverse = "inverse" in ready ? ready.inverse : {};
        // It stopped at another line, and that could not be written down.
        editor.drift = 4;
        expect(await effects.make(act, inverse, () => Promise.reject(new Error(story)))).toEqual(
            { kind: "unsure", code: "interrupted", detail: "VS Code was interrupted while it was showing the file" });
        expect(troubles).toEqual([`Error: ${story}`]);
    });

    it("does not wait for ever, and claims nothing while a file could still open", async () => {
        editor.opens(file("draft.ts"), 7);
        const act = resume(file("parser.ts"), 88), ready = await effects.prepare(act), inverse = "inverse" in ready ? ready.inverse : {};
        vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
        let goOn = (): void => undefined;
        // VS Code hangs before it has done anything, and does it all the same when it is back.
        const show = editor.show.bind(editor);
        vi.spyOn(editor, "show").mockImplementationOnce(async (...asked) => {
            await new Promise<void>((resolve) => { goOn = resolve; });
            return show(...asked);
        });
        const making = effects.make(act, inverse, () => Promise.resolve());
        await vi.advanceTimersByTimeAsync(10_000);
        expect(await making).toMatchObject({ kind: "unsure", code: "interrupted" });
        expect([editor.looks, await effects.find(inverse)]).toMatchObject(["[draft.ts:7]", { kind: "unsure", code: "cannot_tell" }]);
        goOn();
        await vi.waitFor(async () => expect(await effects.find(inverse)).toMatchObject({ kind: "standing" }));
        expect(await effects.undo(inverse, true)).toMatchObject({ kind: "undone" });
        expect([editor.looks, vi.getTimerCount()]).toEqual(["[draft.ts:7]", 0]);
    });

    it("claims nothing as long as VS Code has not said which tabs there are, and can be asked again", async () => {
        editor.opens(file("draft.ts"), 7);
        const act = resume(file("parser.ts"), 88), inverse = await make(act);
        editor.isKnown = false;
        expect([await effects.prepare(act), await effects.find(inverse), await effects.undo(inverse, true)]).toEqual([
            { kind: "refused", code: "cannot_prepare", detail: "VS Code was interrupted before it did anything" },
            { kind: "unsure", code: "cannot_tell", detail: "VS Code was interrupted while it was looking" },
            { kind: "stuck", code: "interrupted", detail: "VS Code was interrupted while it was going back" },
        ]);
        expect(troubles).toHaveLength(3);
        editor.isKnown = true;
        expect(await effects.undo(inverse, true)).toMatchObject({ kind: "undone" });
    });
});

describe("after a death", () => {
    it("finds what stands, and only that", async () => {
        editor.opens(file("draft.ts"), 7);
        const inverse = await make(resume(file("parser.ts"), 88));
        expect(await effects.find(inverse)).toMatchObject({ kind: "standing" });
        editor.opens(file("draft.ts"), 7);
        expect(await effects.find(inverse)).toMatchObject({ kind: "standing" });
        editor.closes("parser.ts");
        expect(await effects.find(inverse)).toEqual({ kind: "absent" });
    });

    it("does not take a file that was open before for something it has done", async () => {
        editor.opens(file("parser.ts"), 3);
        const ready = await effects.prepare(resume(file("parser.ts"), 88));
        const inverse = "inverse" in ready ? ready.inverse : {};
        expect(await effects.find(inverse)).toEqual({ kind: "absent" });
        await make(resume(file("parser.ts"), 88));
        expect(await effects.find(inverse)).toMatchObject({ kind: "standing" });
        editor.opensSomethingElse("preview of a page");
        expect(await effects.find(inverse)).toEqual({ kind: "absent" });
    });
});
