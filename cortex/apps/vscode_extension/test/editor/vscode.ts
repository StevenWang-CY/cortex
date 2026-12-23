/** The `vscode` module for tests: the part of its API that the extension uses, on one `EditorWindow`. */
import { randomUUID } from "node:crypto";
import path from "node:path";
import {
    DiagnosticSeverity, EventEmitter, Position, Range, Selection, StatusBarAlignment, TabInputNotebook, TabInputText, TabInputTextDiff,
    TabInputWebview, TextDocumentSaveReason, Uri,
} from "./shapes";
import { EditorWindow } from "./window";

export {
    DiagnosticSeverity, Position, Range, Selection, StatusBarAlignment, TabInputNotebook, TabInputText, TabInputTextDiff, TabInputWebview,
    TextDocumentSaveReason, Uri,
};

interface Listening { dispose(): void }

class StatusBarItem {
    name = "";
    text = "";
    tooltip = "";
    command = "";
    color: unknown = undefined;
    backgroundColor: unknown = undefined;
    visible = false;
    gone = false;
    constructor(readonly id: string) {}
    show(): void { this.visible = true; }
    dispose(): void { this.gone = true; }
}

/** Everything a test can set up beforehand, or look at afterwards. */
export class World {
    window = new EditorWindow();
    folders: string[] = [];
    readonly settings = new Map<string, unknown>();
    readonly settingsChanged = new EventEmitter<{ affectsConfiguration(name: string): boolean }>();
    readonly statusBar: StatusBarItem[] = [];
    readonly views = new Map<string, { resolveWebviewView(view: unknown): void }>();
    readonly extensions = new Map<string, unknown>();
    /** Lines in the log, and every message box. There should never be one. */
    readonly log: string[] = [];
    readonly boxes: string[] = [];
    readonly opened: string[] = [];
    diagnostics: unknown[] = [];
    symbols: unknown = [];
    /** Whether this window has the keyboard. */
    focused = false;
    readonly focusChanged = new EventEmitter<{ readonly focused: boolean }>();
    /** What VS Code calls the window for as long as it is open. */
    session = `${randomUUID()}1900000000000`;
    /** A task, a command in a terminal and a debug session, as they end. */
    readonly taskEnded = new EventEmitter<{ readonly exitCode: number | undefined }>();
    readonly commandEnded = new EventEmitter<{ readonly exitCode: number | undefined }>();
    readonly debugEnded = new EventEmitter<{ readonly parentSession?: object }>();

    /** Somebody comes to this window, or leaves it for another one. */
    focus(focused: boolean): void {
        this.focused = focused;
        this.focusChanged.fire({ focused });
    }

    set(name: string, value: unknown): void {
        this.settings.set(name, value);
        this.settingsChanged.fire({ affectsConfiguration: (asked) => name === asked || name.startsWith(`${asked}.`) });
    }
}

let world = new World();

/** Start with an empty window. */
export function newWorld(): World {
    world = new World();
    return world;
}

const box = (kind: string) => (text: string): Promise<undefined> => {
    world.boxes.push(`${kind}: ${text}`);
    return Promise.resolve(undefined);
};

export const window = {
    get activeTextEditor() { return world.window.activeTextEditor; },
    get visibleTextEditors() { return world.window.visibleTextEditors; },
    get state() { return { focused: world.focused, active: world.focused }; },
    onDidChangeWindowState: (listener: Parameters<World["focusChanged"]["event"]>[0]) => world.focusChanged.event(listener),
    get tabGroups() {
        const { window } = world, groups = window.tabGroups;
        return {
            get all() { return groups.all; }, get activeTabGroup() { return groups.activeTabGroup; },
            close: (tab: object, preserveFocus?: boolean) => window.close(tab, preserveFocus),
            onDidChangeTabs: window.tabsChanged.event, onDidChangeTabGroups: window.groupsChanged.event,
        };
    },
    showTextDocument: (uri: Uri, options: Parameters<EditorWindow["show"]>[1] = {}) => world.window.show(uri, options),
    createStatusBarItem(id: string) {
        const item = new StatusBarItem(id);
        world.statusBar.push(item);
        return item;
    },
    createOutputChannel() {
        const at = (level: string) => (text: string): void => { world.log.push(`${level}: ${text}`); };
        return { debug: at("debug"), info: at("info"), warn: at("warn"), error: at("error"), clear: () => { world.log.length = 0; }, dispose: () => undefined };
    },
    onDidEndTerminalShellExecution: (listener: Parameters<World["commandEnded"]["event"]>[0]) => world.commandEnded.event(listener),
    registerWebviewViewProvider(id: string, provider: { resolveWebviewView(view: unknown): void }): Listening {
        world.views.set(id, provider);
        return { dispose: () => world.views.delete(id) };
    },
    showInformationMessage: box("information"),
    showWarningMessage: box("warning"),
    showErrorMessage: box("error"),
};

export const workspace = {
    /** There is no list if there is no folder. */
    get workspaceFolders() { return world.folders.length > 0 ? world.folders.map((folder) => ({ uri: Uri.file(folder), name: path.basename(folder) })) : undefined; },
    getWorkspaceFolder: (uri: Uri) => workspace.workspaceFolders?.find((folder) => uri.path.startsWith(`${folder.uri.path}/`)),
    openTextDocument: (uri: Uri) => Promise.resolve().then(() => world.window.openDocument(uri)),
    getConfiguration: (section: string) => ({
        get: (name: string, usual: unknown) => world.settings.get(`${section}.${name}`) ?? usual,
    }),
    onDidChangeConfiguration: (listener: Parameters<World["settingsChanged"]["event"]>[0]) => world.settingsChanged.event(listener),
    onWillRenameFiles: (listener: Parameters<EditorWindow["renaming"]["event"]>[0]) => world.window.renaming.event(listener),
    onWillSaveTextDocument: (listener: Parameters<EditorWindow["saving"]["event"]>[0]) => world.window.saving.event(listener),
    onDidSaveTextDocument: (listener: Parameters<EditorWindow["saved"]["event"]>[0]) => world.window.saved.event(listener),
};

export const tasks = { onDidEndTaskProcess: (listener: Parameters<World["taskEnded"]["event"]>[0]) => world.taskEnded.event(listener) };
export const debug = { onDidTerminateDebugSession: (listener: Parameters<World["debugEnded"]["event"]>[0]) => world.debugEnded.event(listener) };

export const languages = { getDiagnostics: () => world.diagnostics };
export const commands = {
    executeCommand: (name: string) =>
        (name === "vscode.executeDocumentSymbolProvider" ? Promise.resolve(world.symbols) : Promise.reject(new Error(`command '${name}' not found`))),
};
export const extensions = { getExtension: (id: string) => world.extensions.get(id) };
export const env = {
    appName: "Cursor",
    get sessionId() { return world.session; },
    openExternal: (uri: Uri) => {
        world.opened.push(uri.toString());
        return Promise.resolve(true);
    },
};
