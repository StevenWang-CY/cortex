import { randomBytes } from "node:crypto";
import * as vscode from "vscode";
import type { Snapshot } from "../snapshot";
import type { Picture, Press } from "./between";

/** The view as `package.json` contributes it. */
export const VIEW = "cortex.today";
/** VS Code provides this command for every view. */
export const OPEN_VIEW = `${VIEW}.focus`;

/**
 * The panel in the side bar.
 *
 * Its document is set once, when VS Code first shows it. After that it only gets
 * pictures to draw. VS Code throws the page away while it is hidden; when it is
 * back, it says so and gets the present picture.
 */
export class Panel implements vscode.WebviewViewProvider {
    private view: vscode.WebviewView | null = null;

    /** `files` is where the page's script, style and font are. */
    constructor(
        private readonly files: vscode.Uri,
        private readonly snapshot: () => Snapshot,
        private readonly pressed: (press: Exclude<Press, { type: "ready" }>) => void,
        /** Whether somebody can see it, whenever that changes. */
        private readonly seen: (on: boolean) => void,
    ) {}

    resolveWebviewView(view: vscode.WebviewView): void {
        this.view = view;
        view.webview.options = { enableScripts: true, localResourceRoots: [this.files] };
        view.webview.onDidReceiveMessage((press: Press) => {
            if (press.type === "ready") this.send(view);
            else this.pressed(press);
        });
        view.onDidChangeVisibility(() => { if (this.view === view) this.seen(view.visible); });
        view.onDidDispose(() => {
            if (this.view !== view) return;
            this.view = null;
            this.seen(false);
        });
        view.webview.html = documentFor(view.webview, this.files);
        this.seen(view.visible);
    }

    /** Show the present snapshot. A page that is hidden asks for it when it is back. */
    draw(): void {
        if (this.view?.visible) this.send(this.view);
    }

    private send(view: vscode.WebviewView): void {
        const picture: Picture = { type: "picture", snapshot: this.snapshot() };
        void view.webview.postMessage(picture);
    }
}

/** A page that may load its own three files, run its own script, and nothing else. */
function documentFor(webview: vscode.Webview, files: vscode.Uri): string {
    const nonce = randomBytes(16).toString("base64");
    const own = webview.cspSource;
    const at = (file: string): string => webview.asWebviewUri(vscode.Uri.joinPath(files, file)).toString();
    const rules = `default-src 'none'; style-src ${own}; font-src ${own}; script-src 'nonce-${nonce}'`;
    return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${rules}">
<meta name="viewport" content="width=device-width">
<title>Cortex</title>
<link rel="stylesheet" href="${at("panel.css")}">
</head>
<body>
<div id="app"></div>
<script nonce="${nonce}" src="${at("panel.js")}"></script>
</body>
</html>`;
}
