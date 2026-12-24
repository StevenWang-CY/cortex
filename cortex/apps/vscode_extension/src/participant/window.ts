/** Who this window is, and what it did before it was reloaded. */
import path from "node:path";
import type * as vscode from "vscode";
import { NOTHING_KEPT } from "@countermand/journal";
import { type Span, wasAgreedIn } from "@shared/wire/forget";
import { FIRST_NAME, FIRST_ROW, inherited, isOver, without } from "./first-version";
import { type Known, WindowJournal } from "./window-journal";

const KEPT = "cortex.journal";
const JOURNALS = "journals";
/** How VS Code names a window. Builds that count nothing call all of theirs the same, and that is no name. */
const SESSION = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}/;

/** The journal this window keeps. Its name is what Cortex calls the window. */
export async function journalOf(
    { workspaceState, globalState, globalStorageUri }: vscode.ExtensionContext,
    session: string,
    log: vscode.LogOutputChannel,
): Promise<WindowJournal> {
    const first = workspaceState.get<string>(FIRST_NAME);
    const before = workspaceState.get<Known["before"]>(KEPT) ?? (first === undefined ? null : { name: first, holder: "" });
    const now = Date.now();
    const row = globalState.get(FIRST_ROW), over = isOver(row, now);
    try {
        const directory = path.join(globalStorageUri.fsPath, JOURNALS);
        const known = { before, session: SESSION.exec(session)?.[0] ?? "" };
        const journal = await WindowJournal.take(directory, known, over ? NOTHING_KEPT : inherited(row, now), now);
        await workspaceState.update(KEPT, { name: journal.name, holder: journal.holder } satisfies Known["before"]);
        await workspaceState.update(FIRST_NAME, undefined);
        // Other windows may still want to copy from it, until nobody can ask about it any more.
        if (over && row !== undefined) await globalState.update(FIRST_ROW, undefined);
        return journal;
    } catch (error) {
        log.error(`The journal cannot be kept, so Cortex will not show files here: ${String(error)}`);
        return WindowJournal.unwritten();
    }
}

/**
 * Forget what windows have done that are closed now, all of it or that of some days. Those that are open look after
 * themselves, and so does this one, which is called `mine`.
 */
export async function forgetClosed(
    { globalState, globalStorageUri }: vscode.ExtensionContext, mine: string, days: readonly Span[] | null = null,
): Promise<void> {
    const row = globalState.get(FIRST_ROW), now = Date.now();
    if (row !== undefined) await globalState.update(FIRST_ROW, days === null ? undefined : without(row, days));
    await WindowJournal.emptyClosed(path.join(globalStorageUri.fsPath, JOURNALS), mine, now, days === null ? null : wasAgreedIn(days, now));
}
