/**
 * Tells Cortex which file is in front in this window, as soon as it is another one: the
 * repository and the path, and nothing of what is in it. While the window is behind another
 * one, or shows something that is no file, it says that there is none.
 *
 * VS Code says when that changes, so nobody has to look again and again.
 */
import * as vscode from "vscode";
import type { FileInFront } from "@shared/generated/cortex_schemas";
import type { Front } from "@shared/wire/front";
import { mayBeTold } from "./context";
import { namesOf, repositoryOf } from "./repositories";

/** Cortex takes no longer path. */
const LONGEST_PATH = 1_024;

export class Whereabouts implements vscode.Disposable {
    /** The one that was looked up last, or null if there was none. Undefined if it is worth another look. */
    private file: string | null | undefined;
    /** To find out where a file belongs takes a moment. Only what was looked up last counts. */
    private looks = 0;
    private readonly listening = [
        vscode.window.onDidChangeWindowState(() => void this.look()),
        vscode.window.tabGroups.onDidChangeTabs(() => void this.look()),
        vscode.window.tabGroups.onDidChangeTabGroups(() => void this.look()),
    ];

    constructor(private readonly front: Pick<Front, "is">) {
        void this.look();
    }

    dispose(): void {
        this.looks += 1;
        for (const one of this.listening) one.dispose();
    }

    private async look(): Promise<void> {
        const file = vscode.window.state.focused ? fileInFront() : null;
        if (file === this.file) return;
        this.file = file;
        const mine = this.looks += 1;
        const found = file === null ? null : await placeOf(file);
        if (mine !== this.looks) return;
        // Git may still have been looking around in the window.
        if (found?.repository === "") this.file = undefined;
        this.front.is(found ? { file: found } : {});
    }
}

/** What the tab in front shows. A notebook is a file as well, and a comparison is about the newer one of two. */
function fileInFront(): string | null {
    const input = vscode.window.tabGroups.all.find((group) => group.isActive)?.activeTab?.input;
    const uri = input instanceof vscode.TabInputText || input instanceof vscode.TabInputNotebook ? input.uri
        : input instanceof vscode.TabInputTextDiff ? input.modified : null;
    return uri && mayBeTold(uri) ? uri.fsPath : null;
}

/** Null if its path is too long to be told. */
async function placeOf(file: string): Promise<FileInFront | null> {
    const found = await repositoryOf(file).catch(() => null);
    const [repository] = found ? namesOf(found.repository) : [];
    const place = found && repository !== undefined ? { repository, path: found.path } : { repository: "", path: file };
    return place.path.length > LONGEST_PATH ? null : place;
}
