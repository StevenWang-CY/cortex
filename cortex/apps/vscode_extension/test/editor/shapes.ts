/** The small classes of the `vscode` module, as its documentation describes them. */
import path from "node:path";

export class Uri {
    private constructor(readonly scheme: string, readonly authority: string, readonly path: string) {}

    static file(file: string): Uri {
        return new Uri("file", "", file);
    }

    static from({ scheme, authority = "", path: where }: { scheme: string; authority?: string; path: string }): Uri {
        return new Uri(scheme, authority, where);
    }

    static parse(text: string): Uri {
        const [, scheme = "file", authority = "", rest = ""] = /^([\w+.-]+):(?:\/\/([^/]*))?(.*)$/.exec(text) ?? [];
        return new Uri(scheme, authority, rest);
    }

    static joinPath(base: Uri, ...parts: string[]): Uri {
        return new Uri(base.scheme, base.authority, path.posix.join(base.path, ...parts));
    }

    get fsPath(): string {
        return this.path;
    }

    toString(): string {
        return `${this.scheme}://${this.authority}${this.path}`;
    }
}

export class Position {
    constructor(readonly line: number, readonly character: number) {}
}

export class Range {
    readonly start: Position;
    readonly end: Position;

    constructor(startLine: number, startCharacter: number, endLine: number, endCharacter: number) {
        this.start = new Position(startLine, startCharacter);
        this.end = new Position(endLine, endCharacter);
    }

    contains({ line }: Position): boolean {
        return line >= this.start.line && line <= this.end.line;
    }
}

export class Selection extends Range {
    readonly anchor: Position;
    readonly active: Position;

    constructor(anchorLine: number, anchorCharacter: number, activeLine: number, activeCharacter: number) {
        super(anchorLine, anchorCharacter, activeLine, activeCharacter);
        this.anchor = this.start;
        this.active = this.end;
    }
}

export class TabInputText {
    constructor(readonly uri: Uri) {}
}

export class TabInputNotebook {
    constructor(readonly uri: Uri) {}
}

export class TabInputTextDiff {
    constructor(readonly original: Uri, readonly modified: Uri) {}
}

export class TabInputWebview {
    constructor(readonly viewType: string) {}
}

export class EventEmitter<T> {
    private readonly listeners = new Set<(event: T) => void>();

    readonly event = (listener: (event: T) => void): { dispose(): void } => {
        this.listeners.add(listener);
        return { dispose: () => this.listeners.delete(listener) };
    };

    fire(event: T): void {
        for (const listener of [...this.listeners]) listener(event);
    }

    get heard(): number {
        return this.listeners.size;
    }
}

export enum StatusBarAlignment { Left = 1, Right = 2 }
export enum DiagnosticSeverity { Error = 0, Warning = 1, Information = 2, Hint = 3 }
export enum TextDocumentSaveReason { Manual = 1, AfterDelay = 2, FocusOut = 3 }
