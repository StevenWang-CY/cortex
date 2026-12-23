/**
 * Tells Cortex when a step of the work is over, so that it can say something about that
 * work then, and not in the middle of a line: somebody has saved a file, or something they
 * had started has ended, well or not. Which file, which command and what came of it is not
 * mentioned.
 */
import * as vscode from "vscode";
import type { StepOver } from "@shared/generated/cortex_schemas";

const BETWEEN_MS = 1_000;

export class Steps implements vscode.Disposable {
    /** Texts that somebody is saving, and not VS Code by itself. */
    private readonly byHand = new Set<vscode.TextDocument>();
    private last = Number.NEGATIVE_INFINITY;
    private readonly listening = [
        vscode.workspace.onWillSaveTextDocument(({ document, reason }) => {
            if (reason === vscode.TextDocumentSaveReason.Manual) this.byHand.add(document);
            else this.byHand.delete(document);
        }),
        vscode.workspace.onDidSaveTextDocument((document) => {
            if (this.byHand.delete(document) && vscode.workspace.getWorkspaceFolder(document.uri)) this.over("saved");
        }),
        vscode.tasks.onDidEndTaskProcess(({ exitCode }) => this.ended(exitCode)),
        vscode.window.onDidEndTerminalShellExecution(({ exitCode }) => this.ended(exitCode)),
        // A session may have started others. The work is over when the first one is.
        vscode.debug.onDidTerminateDebugSession(({ parentSession }) => { if (!parentSession) this.over("ended"); }),
    ];

    /** `say` sends it. False if nobody wants to hear it. */
    constructor(private readonly say: (step: StepOver) => boolean) {}

    dispose(): void {
        for (const one of this.listening) one.dispose();
    }

    /** Without a code somebody has stopped it, or nobody can tell. */
    private ended(code: number | undefined): void {
        if (code !== undefined) this.over(code === 0 ? "ended" : "failed");
    }

    /** What was over in the same second is not worth a word of its own, and nothing is said later. */
    private over(what: StepOver["what"]): void {
        const now = performance.now();
        if (vscode.window.state.focused && now - this.last >= BETWEEN_MS && this.say({ what })) this.last = now;
    }
}
