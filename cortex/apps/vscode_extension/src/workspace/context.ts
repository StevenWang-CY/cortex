/**
 * What the person is working on in this window, for Cortex on this Mac to work
 * out what could help. It is gathered when Cortex asks, and at no other time.
 *
 * Only the file in front is described, and an unsaved text if the person allows
 * it: never output, settings, comparisons or a terminal. The code goes along
 * unless `cortex.shareEditorContent` is off. Of a file that Git leaves out,
 * nothing is told but its path and which lines are visible.
 */
import * as vscode from "vscode";
import { textInFront } from "./front";
import { isLeftOut, repositoryOf } from "./repositories";

type Severity = "error" | "warning" | "info" | "hint";

interface Problem {
    readonly severity: Severity;
    readonly message: string;
    readonly line: number;
    readonly column: number;
    readonly source: string | null;
    readonly code: string | null;
}

/** `EditorContext` in `cortex/libs/schemas/context.py`. */
interface EditorContext {
    readonly file_path: string;
    readonly visible_range: readonly [first: number, last: number];
    readonly visible_code: string;
    readonly symbol_at_cursor: string | null;
    readonly diagnostics: readonly Problem[];
}

/** About two thousand tokens. */
const MOST_CODE = 8_000;
const MOST_PROBLEMS = 50;
const LONGEST_MESSAGE = 500;
const LONGEST_NAME = 200;

const SEVERITIES: Readonly<Record<vscode.DiagnosticSeverity, Severity>> = {
    [vscode.DiagnosticSeverity.Error]: "error",
    [vscode.DiagnosticSeverity.Warning]: "warning",
    [vscode.DiagnosticSeverity.Information]: "info",
    [vscode.DiagnosticSeverity.Hint]: "hint",
};

export async function editorContext(): Promise<{ readonly editor_context: EditorContext | Readonly<Record<string, never>> }> {
    const editor = textInFront();
    if (!editor || !mayBeTold(editor.document.uri)) return { editor_context: {} };
    const { document, document: { uri }, selection: { active } } = editor;
    const [first, last] = linesInSight(editor);
    // If nobody can tell, it is one.
    const secret = await isSecret(uri).catch(() => true);
    return {
        editor_context: {
            file_path: uri.fsPath,
            visible_range: [first, last],
            visible_code: !secret && setting("shareEditorContent", true) ? textOf(document, first, last) : "",
            symbol_at_cursor: secret ? null : await symbolAt(uri, active),
            diagnostics: secret ? [] : problemsIn(uri, active.line),
        },
    };
}

function setting(name: string, usual: boolean): boolean {
    return vscode.workspace.getConfiguration("cortex").get(name, usual);
}

/** Whether Cortex may learn that somebody has this in front of them. */
export function mayBeTold({ scheme }: vscode.Uri): boolean {
    return scheme === "file" || (scheme === "untitled" && setting("shareUntitledDocuments", false));
}

async function isSecret({ fsPath }: vscode.Uri): Promise<boolean> {
    const found = await repositoryOf(fsPath);
    return found !== null && isLeftOut(found);
}

/** Counted from one. A text that was opened this very moment has nothing on the screen yet, but it has a cursor. */
function linesInSight({ visibleRanges, selection }: vscode.TextEditor): [first: number, last: number] {
    const { start, end } = visibleRanges[0] ?? selection;
    return [start.line + 1, end.line + 1];
}

function textOf(document: vscode.TextDocument, first: number, last: number): string {
    return document.getText(new vscode.Range(first - 1, 0, last, 0)).slice(0, MOST_CODE);
}

/** The worst come first, and of those the nearest. A file can have thousands. */
function problemsIn(uri: vscode.Uri, line: number): Problem[] {
    const far = ({ range }: vscode.Diagnostic): number => Math.abs(range.start.line - line);
    return vscode.languages.getDiagnostics(uri)
        .toSorted((one, other) => one.severity - other.severity || far(one) - far(other))
        .slice(0, MOST_PROBLEMS)
        .map(describe);
}

function describe({ severity, message, range, source, code }: vscode.Diagnostic): Problem {
    const named = typeof code === "object" ? code.value : code;
    return {
        severity: SEVERITIES[severity],
        message: message.slice(0, LONGEST_MESSAGE),
        line: range.start.line + 1,
        column: range.start.character,
        source: source?.slice(0, LONGEST_NAME) ?? null,
        code: named === undefined ? null : String(named).slice(0, LONGEST_NAME),
    };
}

/** The innermost function, class or variable around the cursor. */
async function symbolAt(uri: vscode.Uri, position: vscode.Position): Promise<string | null> {
    try {
        const symbols = await vscode.commands.executeCommand<vscode.DocumentSymbol[] | undefined>("vscode.executeDocumentSymbolProvider", uri);
        return innermost(symbols ?? [], position)?.name.slice(0, LONGEST_NAME) ?? null;
    } catch {
        return null;
    }
}

function innermost(symbols: readonly vscode.DocumentSymbol[], position: vscode.Position): vscode.DocumentSymbol | null {
    const around = symbols.find((symbol) => symbol.range.contains(position));
    return around ? innermost(around.children, position) ?? around : null;
}
