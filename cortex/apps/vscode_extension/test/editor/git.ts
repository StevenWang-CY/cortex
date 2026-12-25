import path from "node:path";
import type { Repository } from "../../src/workspace/repositories";
import { EventEmitter, Uri } from "./shapes";
import type { World } from "./vscode";

interface Options {
    readonly branch?: string;
    readonly remotes?: Readonly<Record<string, string>>;
    /** File names that Git is told to leave out. */
    readonly ignores?: readonly string[];
}

export function repository(root: string, { branch, remotes = {}, ignores = [] }: Options = {}): Repository {
    return {
        rootUri: Uri.file(root) as never,
        state: {
            HEAD: branch === undefined ? {} : { name: branch },
            remotes: Object.entries(remotes).map(([name, fetchUrl]) => ({ name, fetchUrl })),
        },
        checkIgnore: (files) => Promise.resolve(new Set(files.filter((file) => ignores.includes(path.basename(file))))),
    };
}

/** VS Code's Git extension, which may still be looking around when it is asked. */
export function installGit(world: World, repositories: readonly Repository[], { enabled = true, ready = true } = {}): { finish(): void; readonly listeners: number } {
    const changed = new EventEmitter<"initialized">();
    const git = { state: ready ? "initialized" : "uninitialized", onDidChangeState: changed.event, repositories: ready ? repositories : [] };
    const exported = {
        enabled,
        getAPI(version: number) {
            if (!enabled || version !== 1) throw new Error("Git model not found");
            return git;
        },
    };
    world.extensions.set("vscode.git", { activate: () => Promise.resolve(exported) });
    return {
        finish() {
            Object.assign(git, { state: "initialized", repositories });
            changed.fire("initialized");
        },
        /** How many still wait for it. */
        get listeners() { return changed.heard; },
    };
}
