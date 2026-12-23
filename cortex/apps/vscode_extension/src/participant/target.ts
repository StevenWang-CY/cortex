/** Which file, and which line of it, somebody agreed to be shown. */
import path from "node:path";
import * as vscode from "vscode";
import type { ManifestAction } from "@shared/generated/cortex_schemas";
import { suggestionOf } from "@shared/wire/manifest";
import { type Problem, within } from "../workspace/files";
import { fileIn } from "../workspace/repositories";

export interface Target {
    readonly file: string;
    /** Counted from one, as people do. */
    readonly line: number;
}

/** Throws if the action is not one that was suggested. */
export async function targetOf(act: ManifestAction): Promise<Target | Problem> {
    const { target = "", metadata = {} } = suggestionOf(act);
    if (act.capability === "open_workspace_file") {
        const { repository, path: relative, line } = metadata;
        if (typeof repository !== "string" || typeof relative !== "string" || !Number.isSafeInteger(line)) {
            throw new Error("the action does not name a file in a repository");
        }
        return at(await fileIn(repository, relative), Number(line));
    }
    const [, file = "", line = "1"] = /^(.*?)(?::(\d+))?$/s.exec(target) ?? [];
    return at(await inWorkspace(file), Number(line));
}

function at(file: string | Problem, line: number): Target | Problem {
    return typeof file === "string" ? { file, line } : file;
}

/** A path as this window reported it, if it still leads to a file in an open folder. */
async function inWorkspace(file: string): Promise<string | Problem> {
    const folder = path.isAbsolute(file) ? vscode.workspace.getWorkspaceFolder(vscode.Uri.file(file)) : undefined;
    if (folder) return within(folder.uri.fsPath, file);
    return { code: "not_open_here", detail: `VS Code does not have the folder of ${path.basename(file)} open` };
}
