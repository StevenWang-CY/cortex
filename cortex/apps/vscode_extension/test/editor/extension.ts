import path from "node:path";
import type { ExtensionContext } from "vscode";
import { Uri } from "./shapes";

/** What VS Code remembers for an extension. It keeps plain data, not the objects it was given. */
export class Memento {
    private readonly kept: Map<string, string>;

    constructor(kept: Readonly<Record<string, unknown>> = {}) {
        this.kept = new Map(Object.entries(kept).map(([key, value]) => [key, JSON.stringify(value)]));
    }

    get(key: string, usual?: unknown): unknown {
        const kept = this.kept.get(key);
        return kept === undefined ? usual : JSON.parse(kept);
    }

    update(key: string, value: unknown): Promise<void> {
        if (value === undefined) this.kept.delete(key);
        else this.kept.set(key, JSON.stringify(value));
        return Promise.resolve();
    }

    keys(): string[] {
        return [...this.kept.keys()];
    }
}

/** What an extension is given at its start. `folder` is where it may keep files. */
export function contextOf(folder: string, workspaceState = new Memento(), globalState = new Memento()): ExtensionContext {
    return {
        subscriptions: [],
        workspaceState,
        globalState,
        globalStorageUri: Uri.file(path.join(folder, "storage")),
        extensionUri: Uri.file("/extension"),
    } as unknown as ExtensionContext;
}
