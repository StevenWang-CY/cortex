/**
 * One editor window, small but working: groups of tabs over real files, a tab in
 * front, preview tabs that the next file replaces, and a cursor in every tab
 * that the editor remembers.
 *
 * `vscode.ts` gives the extension its usual API to it. What a person does in the
 * window has methods of its own.
 */
import { readFileSync, renameSync, utimesSync, writeFileSync } from "node:fs";
import { EventEmitter, Range, Selection, TabInputText, TabInputWebview, TextDocumentSaveReason, Uri } from "./shapes";

interface Text {
    readonly uri: Uri;
    readonly lines: string[];
    dirty: boolean;
}

interface Tab {
    readonly text: Text | null;
    /** For a tab without a text: what it is called, and what VS Code says that it shows. */
    readonly kind: string;
    readonly input?: object;
    preview: boolean;
    pinned: boolean;
    selection: Selection;
    /** The first line on the screen, once somebody has scrolled. Before that it is a few lines above the cursor. */
    top: number | null;
    /** The latest one in a group comes forward when the one in front is closed. */
    used: number;
}

interface Group {
    tabs: Tab[];
    front: Tab | null;
}

interface ShowOptions {
    readonly viewColumn?: number;
    readonly preview?: boolean;
    readonly preserveFocus?: boolean;
    readonly selection?: Range;
}

const TOP = new Selection(0, 0, 0, 0);

export class EditorWindow {
    private groups: Group[] = [{ tabs: [], front: null }];
    private active = 0;
    private uses = 0;
    /** The next so many attempts to show or close something fail. */
    failures = 0;
    /** The editor stops so many lines further down than it was told to. */
    drift = 0;
    /** After a tab was closed, the one beside it comes forward, and not the one that was used last. People can choose this. */
    takesNeighbour = false;
    /** What was shown, and what was closed, by a program. */
    readonly log: string[] = [];
    /** Called after each of these, before the program hears of it. */
    afterwards: (what: "show" | "close") => Promise<void> = () => Promise.resolve();
    /** What VS Code tells about tabs, about whole groups of them, and before a file gets another name. */
    readonly tabsChanged = new EventEmitter<unknown>();
    readonly groupsChanged = new EventEmitter<unknown>();
    readonly renaming = new EventEmitter<{ readonly files: readonly { readonly oldUri: Uri; readonly newUri: Uri }[] }>();
    /** Before a text is written, with the reason, and afterwards. */
    readonly saving = new EventEmitter<{ readonly document: object; readonly reason: TextDocumentSaveReason }>();
    readonly saved = new EventEmitter<object>();

    // -- what a program can do ---------------------------------------------------

    openDocument(uri: Uri): object {
        return this.documentOf(this.textOf(uri));
    }

    async show(uri: Uri, { viewColumn, preview = true, preserveFocus = false, selection }: ShowOptions): Promise<object> {
        this.mayFail();
        const text = this.textOf(uri);
        const column = viewColumn === undefined || viewColumn < 1 ? this.active : viewColumn - 1;
        const group = this.groups[column] ?? this.groups[this.groups.push({ tabs: [], front: null }) - 1];
        if (!group) throw new Error("no such group");
        const tab = tabIn(group, uri) ?? this.add(group, text, preview);
        if (!preview) tab.preview = false;
        if (selection) {
            tab.selection = within(text, selection, this.drift);
            tab.top = null;
        }
        if (!preserveFocus) this.active = this.groups.indexOf(group);
        this.bringForward(group, tab);
        this.log.push(`show ${nameOf(tab)}:${tab.selection.active.line + 1}`);
        await this.afterwards("show");
        return this.editorOf(tab, this.groups.indexOf(group));
    }

    async close(shown: object, preserveFocus = false): Promise<boolean> {
        this.mayFail();
        const [group, tab] = this.groups.flatMap((one) => one.tabs.map((each) => [one, each] as const))
            .find(([, each]) => this.shown.get(each) === shown) ?? [];
        if (!group || !tab) throw new Error("Tab close: Invalid tab not found!");
        // The editor would ask whether to save, and nobody is there to answer.
        if (tab.text?.dirty) return false;
        this.log.push(`close ${nameOf(tab)}${preserveFocus ? "" : ", and take the keyboard"}`);
        this.remove(group, tab);
        await this.afterwards("close");
        return true;
    }

    // -- what a program can see --------------------------------------------------

    private shown = new Map<Tab, object>();
    /** What was seen last, and in which window. */
    private seen: { readonly of: string; readonly groups: { readonly all: readonly object[]; readonly activeTabGroup: object } } | null = null;

    /** A text that was opened this very moment has no lines on the screen yet. */
    isLaidOut = true;

    /** At its start a program may be faster than what it is told about the tabs. */
    isKnown = true;

    /** Tab objects are made anew after every change, so one that was kept is of no use. */
    get tabGroups(): { readonly all: readonly object[]; readonly activeTabGroup: object } {
        if (!this.isKnown) return { all: [], get activeTabGroup(): object { throw new Error("no group is active"); } };
        const of = this.looks + this.groups.flatMap(({ tabs }) => tabs).map(({ pinned }) => pinned).join();
        if (this.seen?.of !== of) this.seen = { of, groups: this.look() };
        return this.seen.groups;
    }

    private look(): { readonly all: readonly object[]; readonly activeTabGroup: object } {
        this.shown = new Map();
        const all = this.groups.map((group, index) => {
            const seen = { viewColumn: index + 1, isActive: index === this.active, tabs: [] as object[], activeTab: undefined as object | undefined };
            for (const tab of group.tabs) {
                const one = {
                    input: tab.text ? new TabInputText(tab.text.uri) : tab.input ?? new TabInputWebview(tab.kind),
                    group: seen, label: nameOf(tab), isActive: tab === group.front,
                    isDirty: tab.text?.dirty ?? false, isPinned: tab.pinned, isPreview: tab.preview,
                };
                this.shown.set(tab, one);
                seen.tabs.push(one);
                if (tab === group.front) seen.activeTab = one;
            }
            return seen;
        });
        return { all, activeTabGroup: all[this.active] ?? {} };
    }

    get visibleTextEditors(): object[] {
        return this.groups.flatMap(({ front }, index) => (front?.text ? [this.editorOf(front, index)] : []));
    }

    /** Set while the cursor is in something that is no file: the output below the code, or a text that was never saved. */
    elsewhere: { readonly uri: Uri; readonly text: string } | null = null;

    get activeTextEditor(): object | undefined {
        if (this.elsewhere) {
            const { uri, text } = this.elsewhere;
            return { document: this.documentOf({ uri, lines: text.split("\n"), dirty: true }), selection: TOP, visibleRanges: [new Range(0, 0, 9, 0)] };
        }
        const front = this.groups[this.active]?.front;
        return front?.text ? this.editorOf(front, this.active) : undefined;
    }

    // -- what the person does ----------------------------------------------------

    /** `scheme` is where the file is from: this Mac, a server, or an earlier version that Git has kept. */
    opens(file: string, line = 1, { beside = false, preview = false, scheme = "file" } = {}): void {
        if (beside) this.active = this.groups.push({ tabs: [], front: null }) - 1;
        const group = this.front, uri = Uri.from({ scheme, path: file });
        const tab = tabIn(group, uri) ?? this.add(group, this.textOf(uri), preview);
        this.bringForward(group, tab);
        this.movesTo(line);
    }

    /** A tab that is no text, for example the preview of a page. `input` is what VS Code says of any other. */
    opensSomethingElse(kind: string, input: object = new TabInputWebview(kind)): void {
        const tab: Tab = { text: null, kind, input, preview: false, pinned: false, selection: TOP, top: null, used: 0 };
        this.front.tabs.push(tab);
        this.bringForward(this.front, tab);
    }

    movesTo(line: number): void {
        const { front } = this.front;
        if (!front) return;
        front.selection = new Selection(line - 1, 0, line - 1, 0);
        front.top = null;
    }

    /** Reading is scrolling. The cursor stays where it is. */
    scrollsTo(line: number): void {
        const { front } = this.front;
        if (front) front.top = line - 1;
    }

    selects(from: readonly [number, number], to: readonly [number, number]): void {
        const { front } = this.front;
        if (front) front.selection = new Selection(...from, ...to);
    }

    types(words: string): void {
        const { front } = this.front;
        if (!front?.text) return;
        const { line } = front.selection.active;
        front.text.lines[line] = `${front.text.lines[line] ?? ""}${words}`;
        front.text.dirty = true;
        front.preview = false;
    }

    /** Of the text in front, unless VS Code does it by itself after a while. */
    saves(reason = TextDocumentSaveReason.Manual): void {
        const text = this.front.front?.text;
        if (!text) return;
        const document = this.documentOf(text);
        this.saving.fire({ document, reason });
        writeFileSync(text.uri.path, text.lines.join("\n"));
        // Each time later than the last, also while the clock of a test stands still.
        const later = new Date(Date.now() + 5_000 + (this.uses += 1));
        utimesSync(text.uri.path, later, later);
        text.dirty = false;
        this.saved.fire(document);
    }

    pins(): void {
        const { front } = this.front;
        if (front) front.pinned = true;
    }

    closes(name: string): void {
        for (const group of [...this.groups]) {
            for (const tab of group.tabs.filter((one) => nameOf(one) === name)) this.remove(group, tab);
        }
    }

    /** All tabs of the group in front, at once. VS Code then only says that the group has changed. */
    closesGroup(): void {
        const { front } = this;
        [front.tabs, front.front] = [[], null];
        this.leave(front);
        this.groupsChanged.fire({});
    }

    /** Drags the tab in front over to a group of its own. It is there before it is gone here. */
    drags(): void {
        const from = this.front, { front } = from;
        if (!front) return;
        const to: Group = { tabs: [{ ...front }], front: null };
        this.active = this.groups.push(to) - 1;
        this.tabsChanged.fire({});
        for (const tab of to.tabs) this.bringForward(to, tab);
        this.remove(from, front);
    }

    /** Gives a file another name, as the explorer does it. Its tab goes along. */
    renames(from: string, to: string): void {
        this.renaming.fire({ files: [{ oldUri: Uri.file(from), newUri: Uri.file(to) }] });
        renameSync(from, to);
        for (const group of this.groups) {
            for (const tab of group.tabs.filter(({ text }) => text?.uri.path === from || text?.uri.path.startsWith(`${from}/`))) {
                const uri = Uri.file(to + (tab.text?.uri.path.slice(from.length) ?? ""));
                const other: Tab = { ...tab, text: tab.text && { ...tab.text, uri } };
                group.tabs.splice(group.tabs.indexOf(tab), 0, other);
                if (group.front === tab) group.front = other;
                this.tabsChanged.fire({});
                this.remove(group, tab);
            }
        }
    }

    // -- what somebody would see ---------------------------------------------------

    /** Every tab, group by group. The one in front has its line, `*` is not saved, `?` is a preview. */
    get looks(): string {
        return this.groups.map(({ tabs, front }, index) => tabs.map((tab) => {
            const marks = `${tab.text?.dirty ? "*" : ""}${tab.preview ? "?" : ""}`;
            const where = tab === front ? `${index === this.active ? "[" : "("}${nameOf(tab)}:${tab.selection.active.line + 1}${index === this.active ? "]" : ")"}` : nameOf(tab);
            return `${where}${marks}`;
        }).join(" ")).join(" | ");
    }

    // -- the parts ---------------------------------------------------------------

    private get front(): Group {
        const group = this.groups[this.active];
        if (!group) throw new Error("the active group is gone");
        return group;
    }

    private add(group: Group, text: Text, preview: boolean): Tab {
        const tab: Tab = { text, kind: "text", preview, pinned: false, selection: TOP, top: null, used: 0 };
        const place = group.tabs.findIndex((one) => one.preview);
        if (preview && place >= 0) group.tabs.splice(place, 1, tab);
        else group.tabs.push(tab);
        this.tabsChanged.fire({});
        return tab;
    }

    private bringForward(group: Group, tab: Tab): void {
        tab.used = this.uses += 1;
        if (group.front === tab) return;
        group.front = tab;
        this.tabsChanged.fire({});
    }

    private remove(group: Group, tab: Tab): void {
        const place = group.tabs.indexOf(tab);
        group.tabs = group.tabs.filter((one) => one !== tab);
        const recent = [...group.tabs].sort((one, other) => other.used - one.used)[0];
        const neighbour = group.tabs[Math.min(place, group.tabs.length - 1)];
        if (group.front === tab) group.front = (this.takesNeighbour ? neighbour : recent) ?? null;
        this.leave(group);
        this.tabsChanged.fire({});
    }

    /** An empty group goes, unless it is the last one. */
    private leave(group: Group): void {
        if (group.tabs.length > 0 || this.groups.length === 1) return;
        const { front } = this;
        this.groups = this.groups.filter((one) => one !== group);
        this.active = Math.max(0, front === group ? Math.min(this.active, this.groups.length - 1) : this.groups.indexOf(front));
    }

    /** One text for all tabs that show the same file, read when it is first asked for. */
    private textOf(uri: Uri): Text {
        const open = this.groups.flatMap(({ tabs }) => tabs).find((tab) => tab.text?.uri.toString() === uri.toString())?.text;
        if (open) return open;
        const read = readFileSync(uri.path, "utf8");
        if (read.includes("\0")) throw new Error(`cannot open ${uri.toString()}. Detail: File seems to be binary and cannot be opened as text`);
        return { uri, lines: read.split("\n"), dirty: false };
    }

    private documentOf({ uri, lines }: Text): object {
        return {
            uri,
            lineCount: lines.length,
            getText: ({ start, end }: Range) => lines.slice(start.line, end.line + 1).map((line, index, all) =>
                line.slice(index === 0 ? start.character : 0, index === all.length - 1 && start.line + index === end.line ? end.character : undefined)).join("\n"),
        };
    }

    private editorOf(tab: Tab, index: number): object {
        const { selection } = tab;
        const first = tab.top ?? Math.max(0, selection.active.line - 5);
        return {
            document: tab.text && this.documentOf(tab.text),
            viewColumn: index + 1,
            selection,
            visibleRanges: this.isLaidOut ? [new Range(first, 0, first + 10, 0)] : [],
        };
    }

    private mayFail(): void {
        if (this.failures === 0) return;
        this.failures -= 1;
        throw new Error("the window is busy");
    }
}

function tabIn({ tabs }: Group, uri: Uri): Tab | undefined {
    return tabs.find(({ text }) => text?.uri.toString() === uri.toString());
}

function nameOf(tab: Tab): string {
    return tab.text?.uri.path.split("/").at(-1) ?? tab.kind;
}

function within({ lines }: Text, { start, end }: Range, drift: number): Selection {
    const line = (wanted: number): number => Math.min(wanted + drift, lines.length - 1);
    return new Selection(line(start.line), start.character, line(end.line), end.character);
}
