import { mkdtempSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { editorContext } from "../src/workspace/context";
import { installGit, repository } from "./editor/git";
import { DiagnosticSeverity, Range, Uri } from "./editor/shapes";
import { newWorld, type World } from "./editor/vscode";

const CODE = Array.from({ length: 99 }, (_, index) => `line ${index + 1}`).join("\n");

let folder: string;
let file: string;
let world: World;

beforeEach(() => {
    folder = realpathSync(mkdtempSync(path.join(tmpdir(), "cortex-context-")));
    file = path.join(folder, "parser.ts");
    writeFileSync(file, CODE);
    world = newWorld();
});
afterEach(() => rmSync(folder, { recursive: true, force: true }));

const gather = async () => (await editorContext()).editor_context;
const problem = (severity: DiagnosticSeverity, message: string, line: number, more: object = {}) =>
    ({ severity, message, range: new Range(line - 1, 4, line - 1, 9), ...more });

describe("what Cortex learns when it asks", () => {
    it("is the file in front and the lines on the screen, and nothing of a terminal or of what was edited where", async () => {
        world.window.opens(file, 20);
        const all = await editorContext();
        expect(Object.keys(all)).toEqual(["editor_context"]);
        expect(all.editor_context).toEqual({
            file_path: file, visible_range: [15, 25],
            visible_code: Array.from({ length: 11 }, (_, index) => `line ${index + 15}\n`).join(""),
            symbol_at_cursor: null, diagnostics: [],
        });
        world.window.scrollsTo(60);
        expect(await gather()).toMatchObject({ visible_range: [60, 70] });
        // Nothing is on the screen yet. That is said as it is, and not guessed.
        world.window.isLaidOut = false;
        expect(await gather()).toMatchObject({ visible_range: [20, 20], visible_code: "line 20\n" });
    });

    it("leaves the code out if the person does not share it", async () => {
        world.set("cortex.shareEditorContent", false);
        world.window.opens(file, 20);
        expect(await gather()).toMatchObject({ file_path: file, visible_range: [15, 25], visible_code: "" });
        expect(JSON.stringify(await gather())).not.toContain("line 2");
    });

    it.each(["output", "vscode-settings", "vscode-userdata", "git", "debug", "walkThrough", "vscode-notebook-cell", "vscode-remote"])(
        "is nothing at all in a document of the kind %s", async (scheme) => {
            world.window.opens(file, 1, { scheme });
            expect(await editorContext()).toEqual({ editor_context: {} });
        });

    it.each([["nothing is open", () => undefined], ["it is no text", () => world.window.opensSomethingElse("preview")]])(
        "is nothing if %s", async (_what, happens) => {
            happens();
            expect(await editorContext()).toEqual({ editor_context: {} });
        });

    it("is still about the file in front after a click into the output below, and nothing of that", async () => {
        world.window.opens(file, 20);
        world.window.elsewhere = { uri: Uri.parse("output:tasks"), text: "secret" };
        expect(await gather()).toMatchObject({ file_path: file, visible_range: [15, 25] });
        expect(JSON.stringify(await gather())).not.toContain("secret");
    });

    it("includes a text that was never saved only if the person allows it", async () => {
        writeFileSync(path.join(folder, "Untitled-1"), "a thought\n");
        world.window.opens(path.join(folder, "Untitled-1"), 1, { scheme: "untitled" });
        expect(await gather()).toEqual({});
        world.set("cortex.shareUntitledDocuments", true);
        expect(await gather()).toMatchObject({ visible_code: "a thought\n" });
    });

    it("includes the innermost name around the cursor", async () => {
        const symbol = (name: string, first: number, last: number, children: object[] = []) => ({ name, range: new Range(first, 0, last, 0), children });
        world.symbols = [symbol("before", 0, 9), symbol("Parser", 10, 60, [symbol("read", 12, 30, [symbol("end", 28, 30)]), symbol("write", 31, 60)])];
        world.window.opens(file, 20);
        expect(await gather()).toMatchObject({ symbol_at_cursor: "read" });
        world.window.movesTo(90);
        expect(await gather()).toMatchObject({ symbol_at_cursor: null });
        world.symbols = undefined;
        expect(await gather()).toMatchObject({ symbol_at_cursor: null });
        world.symbols = [symbol("n".repeat(300), 0, 99)];
        expect(await gather()).toMatchObject({ symbol_at_cursor: "n".repeat(200) });
    });

    it("is no more code than a model can use", async () => {
        writeFileSync(file, `${"x".repeat(20_000)}\n`);
        world.window.opens(file);
        const { visible_code: code } = await gather() as { readonly visible_code?: string };
        expect(code).toHaveLength(8_000);
    });
});

describe("the problems in the file", () => {
    it("are counted as people do", async () => {
        world.window.opens(file);
        world.diagnostics = [
            problem(DiagnosticSeverity.Error, "not a function", 212, { source: "ts", code: { value: 2349, target: "https://example.com" } }),
            problem(DiagnosticSeverity.Warning, "too long", 212, { source: "s".repeat(300), code: "c".repeat(300) }),
            problem(DiagnosticSeverity.Information, "spelling", 212, { code: 7 }),
            problem(DiagnosticSeverity.Hint, "unused", 212),
        ];
        expect(await gather()).toMatchObject({ diagnostics: [
            { severity: "error", message: "not a function", line: 212, column: 4, source: "ts", code: "2349" },
            { severity: "warning", message: "too long", line: 212, column: 4, source: "s".repeat(200), code: "c".repeat(200) },
            { severity: "info", message: "spelling", line: 212, column: 4, source: null, code: "7" },
            { severity: "hint", message: "unused", line: 212, column: 4, source: null, code: null },
        ] });
    });

    it("are at most fifty, the worst ones, and of those the nearest", async () => {
        world.window.opens(file, 500);
        const many = Array.from({ length: 6_000 }, (_, index) => problem(DiagnosticSeverity.Warning, `warning ${"x".repeat(2_000)}`, index + 1));
        world.diagnostics = [...many, problem(DiagnosticSeverity.Error, "far away", 9_000)];
        const { diagnostics = [] } = await gather() as { readonly diagnostics?: readonly { readonly message: string; readonly line: number }[] };
        expect(diagnostics).toHaveLength(50);
        expect(diagnostics[0]).toMatchObject({ message: "far away", line: 9_000 });
        expect(diagnostics.slice(1).every(({ line }) => Math.abs(line - 500) <= 25)).toBe(true);
        expect(Math.max(...diagnostics.map(({ message }) => message.length))).toBe(500);
    });
});

describe("a file that Git is told to leave out", () => {
    const secrets = (checkIgnore: () => Promise<Set<string>>): void => {
        installGit(world, [{ ...repository(folder, { remotes: { origin: "https://github.com/a/b" } }), checkIgnore }]);
        writeFileSync(path.join(folder, ".env"), "API_KEY=very-secret\n");
        world.window.opens(path.join(folder, ".env"));
        world.symbols = [{ name: "API_KEY very-secret", range: new Range(0, 0, 9, 0), children: [] }];
        world.diagnostics = [problem(DiagnosticSeverity.Warning, "very-secret looks like a key", 1)];
    };

    it.each([
        ["is known by its name only", () => Promise.resolve(new Set([".env"]))],
        ["is taken for one if nobody can tell", () => Promise.reject(new Error("Git is broken"))],
    ])("%s, for it may well be a secret", async (_what, ignored) => {
        secrets(ignored);
        expect(await gather()).toEqual({
            file_path: path.join(folder, ".env"), visible_range: [1, 11], visible_code: "", symbol_at_cursor: null, diagnostics: [],
        });
    });

    it("is told apart from the others", async () => {
        secrets(() => Promise.resolve(new Set()));
        expect(await gather()).toMatchObject({ visible_code: "API_KEY=very-secret\n", symbol_at_cursor: "API_KEY very-secret" });
    });
});
