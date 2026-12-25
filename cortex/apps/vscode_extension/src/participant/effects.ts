/**
 * Everything Cortex can do to an editor window for somebody, and how it takes
 * that back: it shows a file at a line, and returns to where the person was.
 *
 * That they have just asked for it is reason enough to take it back, also while
 * reading. But a file that the person has edited or pinned, or has open twice, is
 * theirs: it stays, and the answer says so. If nobody has just asked, whatever they
 * have in sight stays as well.
 */
import { promises as fs } from "node:fs";
import path from "node:path";
import * as vscode from "vscode";
import type { Inverse } from "@countermand/journal";
import {
    type Absent, type Already, type Effects, type Gone, type Left, type Made, type Ready, type Refused,
    sameMoment, type Standing, type Stuck, type Undone, type Unmade, type Unsure,
} from "@countermand/participant";
import type { ManifestAction } from "@shared/generated/cortex_schemas";
import { inTime } from "@shared/wire/in-time";
import { textInFront } from "../workspace/front";
import { targetOf } from "./target";

type Spot = readonly [line: number, character: number];

/** A text and the selection in it. */
type Place = { readonly file: string; readonly from: Spot; readonly to: Spot };

/** Where Cortex has taken the person, and what it takes to recognise that and to go back. */
type Visit = {
    readonly file: string;
    readonly line: number;
    readonly since: number;
    /** There was no tab with this file before. */
    readonly opened: boolean;
    /** When the file was last written, as of then. Null if nobody could tell. */
    readonly written: number | null;
    /** Where the person was. Null if that was no text, or nothing at all. */
    readonly back: Place | null;
};

/** VS Code answers at once. It may never come back from a call, and everything else waits for the one at hand. */
const PATIENCE_MS = 10_000;

/** `trouble` is for the log: the text of an error can name files, so it goes nowhere else. */
export function editorEffects(trouble: (error: unknown) => void): Effects<ManifestAction> {
    /** Files that VS Code is opening. They may still appear when nobody waits for them any more. */
    const opening = new Set<string>();
    const or = <Asked extends unknown[], Answer>(otherwise: Answer, work: (...asked: Asked) => Answer | Promise<Answer>) =>
        async (...asked: Asked): Promise<Answer> => {
            try {
                return await work(...asked);
            } catch (error) {
                trouble(error);
                return otherwise;
            }
        };
    return {
        prepare: or<[ManifestAction], Ready | Already | Refused>(
            { kind: "refused", code: "cannot_prepare", detail: "VS Code was interrupted before it did anything" },
            (act) => inTime(prepare(act), PATIENCE_MS)),
        make: or<[ManifestAction, Inverse, Amend], Made | Unmade | Unsure>(
            { kind: "unsure", code: "interrupted", detail: "VS Code was interrupted while it was showing the file" },
            (_act, inverse, amend) => make(inverse, amend, opening, trouble)),
        find: or<[Inverse], Standing | Absent | Unsure>(
            { kind: "unsure", code: "cannot_tell", detail: "VS Code was interrupted while it was looking" },
            (inverse) => {
                const visit = visitIn(inverse);
                if (opening.has(visit.file)) throw new Error("VS Code is still opening it");
                return isThere(visit) ? { kind: "standing", inverse } : { kind: "absent" };
            }),
        undo: or<[Inverse, boolean], Undone | Gone | Left | Stuck>(
            { kind: "stuck", code: "interrupted", detail: "VS Code was interrupted while it was going back" },
            (inverse, asked) => inTime(undo(inverse, asked), PATIENCE_MS)),
    };
}

/**
 * Whether it is certain that no tab is left of the file that was shown. Every
 * window has a group of tabs, also an empty one, so without any VS Code has not
 * said yet what is open.
 */
export function isClosed(inverse: Inverse): boolean {
    return vscode.window.tabGroups.all.length > 0 && tabsOf(visitIn(inverse).file).length === 0;
}

/** Whether what was shown is this file, or lies in this folder. */
export function isPartOf(inverse: Inverse, place: string): boolean {
    const { file } = visitIn(inverse);
    return file === place || file.startsWith(place + path.sep);
}

// -- doing -------------------------------------------------------------------------

async function prepare(act: ManifestAction): Promise<Ready | Already | Refused> {
    const wanted = await targetOf(act);
    if ("code" in wanted) return { kind: "refused", ...wanted };
    const { file } = wanted, name = path.basename(file);
    const lines = await linesIn(file);
    if (lines === null) return { kind: "refused", code: "not_text", detail: `VS Code cannot show ${name} as text` };
    // It may be shorter here than where somebody left it.
    const line = Math.min(Math.max(wanted.line, 1), lines) - 1;

    const back = placeInFront();
    if (back?.file === file && back.to[0] === line) return { kind: "already", detail: "You were there already", seen: { line } };
    const opened = tabsOf(file).length === 0;
    if (!opened && !back && vscode.window.tabGroups.activeTabGroup.activeTab) {
        const detail = `VS Code has ${name} open already, and could not return to what is in front of you`;
        return { kind: "refused", code: "no_way_back", detail };
    }
    const visit: Visit = { file, line, since: Date.now(), opened, written: await writtenAt(file), back };
    return { kind: "ready", inverse: visit };
}

type Amend = (inverse: Inverse) => Promise<void>;

async function make(inverse: Inverse, amend: Amend, opening: Set<string>, trouble: (error: unknown) => void): Promise<Made | Unmade | Unsure> {
    const visit = visitIn(inverse), { file, line } = visit, name = path.basename(file);
    let reached: Place;
    try {
        opening.add(file);
        reached = await inTime(show(file, { from: [line, 0], to: [line, 0] }).finally(() => opening.delete(file)), PATIENCE_MS);
    } catch (error) {
        trouble(error);
        return opening.has(file) || isThere(visit)
            ? { kind: "unsure", code: "interrupted", detail: `VS Code stopped while it was opening ${name}` }
            : { kind: "unmade", code: "not_shown", detail: `VS Code did not open ${name}` };
    }
    if (reached.file === file && reached.to[0] === line) {
        return { kind: "made", detail: `VS Code shows ${name}, line ${line + 1}`, seen: { line } };
    }
    // The place to leave again is the one it reached, not the one it was meant to reach.
    await amend({ ...inverse, line: reached.to[0] });
    return { kind: "unsure", code: "elsewhere", detail: `VS Code stopped at another line of ${name}` };
}

/** Whether anything of it is there, right after it was made or may have been. */
function isThere({ file, line, opened }: Visit): boolean {
    const place = placeInFront();
    return opened ? tabsOf(file).length > 0 : place?.file === file && place.to[0] === line;
}

// -- taking back -------------------------------------------------------------------

async function undo(inverse: Inverse, asked: boolean): Promise<Undone | Gone | Left | Stuck> {
    const visit = visitIn(inverse), { file, opened } = visit;
    if (opened && isClosed(inverse)) return { kind: "gone", detail: "It was closed already", seen: null };
    if (!opened && placeInFront()?.file !== file) return { kind: "gone", detail: "You had moved on already", seen: null };
    const stays = await reasonToLeave(visit, asked);
    if (stays) return left(stays);
    return opened ? closeAgain(visit) : goBack(visit);
}

/** Why the file stays where it is, if it does. */
async function reasonToLeave({ file, line, since, opened, written }: Visit, asked: boolean): Promise<string | null> {
    if (opened) {
        const tabs = tabsOf(file);
        if (tabs.length > 1) return "You have opened it a second time";
        if (tabs.some((tab) => tab.isPinned)) return "You have pinned it";
        if (tabs.some((tab) => tab.isDirty)) return "You have worked on it";
        // Saved by the person, or written by another program. Nobody can tell from here.
        const now = await writtenAt(file);
        if (now !== written) return now === null ? "It is no longer on the disk" : "It has changed since";
    }
    // Behind other tabs nobody is using it.
    if (asked || !tabsOf(file).some((tab) => tab.isActive)) return null;
    if (!sameMoment(since, Date.now())) return "The file was in use and stays";
    const place = placeInFront();
    return place?.file === file && place.to[0] !== line ? "You have moved on in it" : null;
}

async function closeAgain({ file, back }: Visit): Promise<Undone | Stuck> {
    // Going back first, so that it does not matter which tab the editor would choose.
    if (placeInFront()?.file === file && back) await showAgain(back, file);
    const [tab] = tabsOf(file);
    if (tab) await vscode.window.tabGroups.close(tab, true);
    return tabsOf(file).length === 0
        ? { kind: "undone", detail: `VS Code closed ${path.basename(file)} again`, seen: null }
        : { kind: "stuck", code: "still_open", detail: `VS Code did not close ${path.basename(file)}` };
}

async function goBack({ back, file }: Visit): Promise<Undone | Left | Stuck> {
    const now = back && await showAgain(back, file);
    if (!now) return left("The place you came from is closed");
    return back.file !== file || now.to[0] === back.to[0]
        ? { kind: "undone", detail: "VS Code is back where you were", seen: null }
        : { kind: "stuck", code: "not_back", detail: "VS Code did not go back" };
}

function left(detail: string): Left {
    return { kind: "left", detail, seen: null };
}

// -- the window --------------------------------------------------------------------

function placeInFront(): Place | null {
    const editor = textInFront();
    return editor?.document.uri.scheme === "file" ? placeIn(editor) : null;
}

function tabsOf(file: string): vscode.Tab[] {
    return vscode.window.tabGroups.all.flatMap((group) => group.tabs).filter(({ input }) =>
        input instanceof vscode.TabInputText && input.uri.scheme === "file" && input.uri.fsPath === file);
}

/** Bring a file forward in the tab it has. A new one is not a preview, which the next click would replace. */
async function show(file: string, selection?: Pick<Place, "from" | "to">): Promise<Place> {
    const [tab] = tabsOf(file);
    return placeIn(await vscode.window.showTextDocument(vscode.Uri.file(file), {
        preview: tab?.isPreview ?? false,
        ...(tab ? { viewColumn: tab.group.viewColumn } : {}),
        ...(selection ? { selection: new vscode.Selection(...selection.from, ...selection.to) } : {}),
    }));
}

/** Return to where the person was, if that tab is still there. In another file the editor remembers the place by itself. */
async function showAgain(back: Place, from: string): Promise<Place | null> {
    return tabsOf(back.file).length > 0 ? show(back.file, back.file === from ? back : undefined) : null;
}

function placeIn({ document, selection: { anchor, active } }: vscode.TextEditor): Place {
    return { file: document.uri.fsPath, from: [anchor.line, anchor.character], to: [active.line, active.character] };
}

/** How long a text is. Looking it up shows nothing. Null if it is none, for example a picture. */
async function linesIn(file: string): Promise<number | null> {
    try {
        return (await vscode.workspace.openTextDocument(vscode.Uri.file(file))).lineCount;
    } catch {
        return null;
    }
}

/** Null if it is not there. */
async function writtenAt(file: string): Promise<number | null> {
    try {
        return (await fs.stat(file)).mtimeMs;
    } catch {
        return null;
    }
}

/** Nobody but `prepare` writes these, and a journal gives back what it was given. */
function visitIn(inverse: Inverse): Visit {
    return inverse as Visit;
}
