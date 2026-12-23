import * as vscode from "vscode";

/**
 * The text the person has in front of them. The output below the code may have
 * the cursor, but nobody works there. A comparison, a picture or the preview of
 * a page is no text.
 */
export function textInFront(): vscode.TextEditor | undefined {
    const { activeTab, viewColumn } = vscode.window.tabGroups.activeTabGroup;
    const input = activeTab?.input;
    if (!(input instanceof vscode.TabInputText)) return undefined;
    const shown = input.uri.toString();
    return vscode.window.visibleTextEditors.find((one) => one.viewColumn === viewColumn && one.document.uri.toString() === shown);
}

/**
 * When somebody was last in this window. Several can be open, and what Cortex
 * asks or does is about the one that was used last.
 */
export class LastUse implements vscode.Disposable {
    private left = 0;
    private readonly listening = vscode.window.onDidChangeWindowState(({ focused }) => { if (!focused) this.left = Date.now(); });

    /** In Unix milliseconds. Zero if nobody was here since the window was opened. */
    get at(): number {
        return vscode.window.state.focused ? Date.now() : this.left;
    }

    dispose(): void {
        this.listening.dispose();
    }
}
