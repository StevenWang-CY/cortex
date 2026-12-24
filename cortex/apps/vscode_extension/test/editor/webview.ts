import type { WebviewView } from "vscode";
import { EventEmitter, type Uri } from "./shapes";

/** A view in the side bar: it is given a document, and passes messages between that page and the extension. */
export class SideBarView {
    /** Every document it was ever given. */
    readonly documents: string[] = [];
    /** Every message to the page. */
    readonly received: unknown[] = [];
    /** What the page may do. */
    options: unknown = null;
    visible = true;
    /** Whoever draws the page hears of every message to it. */
    passes: (message: unknown) => void = () => undefined;
    private readonly said = new EventEmitter<unknown>();
    private readonly gone = new EventEmitter<undefined>();
    private readonly turned = new EventEmitter<undefined>();

    /** As the extension sees it. */
    get view(): WebviewView {
        const { documents, received, said, gone, turned } = this;
        const may = (options: unknown): void => { this.options = options; };
        const passes = (message: unknown): void => { this.passes(message); };
        const webview = {
            set options(options: unknown) { may(options); },
            cspSource: "https://files.example",
            get html() { return documents.at(-1) ?? ""; },
            set html(html: string) { documents.push(html); },
            asWebviewUri: (uri: Uri) => ({ toString: () => `https://files.example${uri.path}` }),
            onDidReceiveMessage: said.event,
            postMessage(message: unknown) {
                received.push(JSON.parse(JSON.stringify(message)));
                passes(message);
                return Promise.resolve(true);
            },
        };
        const isVisible = (): boolean => this.visible;
        return { webview, get visible() { return isVisible(); }, onDidDispose: gone.event, onDidChangeVisibility: turned.event } as unknown as WebviewView;
    }

    /** Somebody folds it away, or opens it again. */
    shows(yes: boolean): void {
        this.visible = yes;
        this.turned.fire(undefined);
    }

    /** The page says something. */
    says(message: unknown): void {
        this.said.fire(message);
    }

    /** VS Code takes the view away. */
    disposes(): void {
        this.gone.fire(undefined);
    }
}
