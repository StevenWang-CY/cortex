import type { OpenFile, WorkspaceReport } from "@shared/generated/cortex_schemas";
import { textInFront } from "./front";
import { isLeftOut, namesOf, openRepositories, repositoryOf } from "./repositories";

const LONGEST_BRANCH = 200;
const MOST_NAMES = 20;

/**
 * What is open here that could be carried on at another Mac: which file of which
 * repository, and the line. Never its text, and never where it lies on this Mac. And
 * the names of all repositories that are open: a file in one of them can be shown here.
 *
 * It is made when Cortex asks for it, and only then.
 */
export async function workspaceReport(): Promise<WorkspaceReport> {
    const [file, repositories] = await Promise.all([fileInFront(), repositoriesHere()]);
    return { pages: [], file, repositories };
}

/** Every repository is in it under the name it was cloned from, before any is there under another one. */
async function repositoriesHere(): Promise<WorkspaceReport["repositories"]> {
    const names = (await openRepositories()).map(namesOf);
    const all = new Set([...names.flatMap((of) => of.slice(0, 1)), ...names.flatMap((of) => of.slice(1))]);
    return [...all].slice(0, MOST_NAMES) as WorkspaceReport["repositories"];
}

async function fileInFront(): Promise<OpenFile | null> {
    const editor = textInFront();
    if (editor?.document.uri.scheme !== "file") return null;
    const found = await repositoryOf(editor.document.uri.fsPath);
    if (!found) return null;
    const { repository, path } = found;
    const [name] = namesOf(repository);
    if (name === undefined || path.startsWith(".git/") || await isLeftOut(found)) return null;
    return {
        repository: name,
        path,
        line: editor.selection.active.line + 1,
        branch: (repository.state.HEAD?.name ?? "").slice(0, LONGEST_BRANCH),
    };
}
