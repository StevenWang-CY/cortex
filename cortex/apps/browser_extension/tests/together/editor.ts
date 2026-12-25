/**
 * The window of an editor, which is a program beside this one, and the page of its panel, in a Chromium
 * of its own and the way VS Code shows it: its document, its content rules, its style and colours.
 */
import { type ChildProcess, spawn } from "node:child_process";
import path from "node:path";
import { createInterface } from "node:readline";
import { type Browser, chromium, type Page } from "playwright-core";
import { STYLE, THEMES } from "../../../vscode_extension/test/panel/themes";
import type { Order, Said, Seen } from "../../../vscode_extension/test/together/orders";
import { playTime } from "./time";

/** Where the model of VS Code says that the page's files are, in whatever folder. */
const FILES = "https://files.example";
const ANSWERS_WITHIN_MS = 10_000;

export interface Place {
    /** The built program of the editor's window, and the built panel. */
    readonly program: string;
    readonly panel: string;
    /** The home folder, with the key in it. */
    readonly home: string;
    /** Where the extension keeps its files, and the folder that is open. */
    readonly keeps: string;
    readonly work: string;
    /** Where Cortex listens. */
    readonly port: number;
}

interface Waits { readonly done: (what: unknown) => void; readonly failed: (why: Error) => void }

export class EditorBeside {
    /** What the page of the panel complains about. */
    readonly complaints: string[] = [];
    /** How often somebody has wanted the app to be opened. */
    opened = 0;
    private readonly waits = new Map<number, Waits>();
    private asked = 0;
    private document = "";
    private picture: unknown = null;
    private browser: Browser | null = null;
    private shown: Page | null = null;

    private constructor(private readonly program: ChildProcess) {}

    static async open(place: Place, ahead: number): Promise<EditorBeside> {
        const { home, keeps, work, port, program } = place;
        const child = spawn(process.execPath, [program, keeps, work, String(port), String(ahead)], {
            stdio: ["pipe", "pipe", "inherit"], env: { ...process.env, HOME: home },
        });
        const editor = new EditorBeside(child);
        await editor.begins();
        await editor.shows(place.panel, ahead);
        return editor;
    }

    /** The page of the panel. */
    get panel(): Page {
        if (!this.shown) throw new Error("the panel is not open");
        return this.shown;
    }

    does(order: Order): Promise<unknown> {
        const id = this.asked += 1;
        return new Promise((resolve, reject) => {
            const late = setTimeout(() => { reject(new Error(`the editor did not answer: ${order.does}`)); }, ANSWERS_WITHIN_MS);
            const over = (): void => { clearTimeout(late); this.waits.delete(id); };
            this.waits.set(id, { done: (what) => { over(); resolve(what); }, failed: (why) => { over(); reject(why); } });
            this.program.stdin?.write(`${JSON.stringify({ id, ...order })}\n`);
        });
    }

    async look(): Promise<Seen> { return await this.does({ does: "look" }) as Seen; }

    async moves(ahead: number): Promise<void> {
        await this.does({ does: "time", ahead });
        await this.panel.evaluate(playTime, ahead);
    }

    async close(): Promise<void> {
        this.program.kill();
        await this.browser?.close();
    }

    // -- how it gets there ------------------------------------------------------------

    private begins(): Promise<void> {
        return new Promise((resolve, reject) => {
            this.program.once("exit", () => { reject(new Error("the editor has ended")); });
            const { stdout } = this.program;
            if (!stdout) throw new Error("nobody can hear the editor");
            createInterface({ input: stdout }).on("line", (line) => {
                const said = JSON.parse(line) as Said;
                if ("up" in said) {
                    this.document = said.up;
                    resolve();
                } else if ("picture" in said) {
                    this.picture = said.picture;
                    void this.draws();
                } else if ("opens" in said) this.opened += 1;
                else if ("failed" in said) this.waits.get(said.id)?.failed(new Error(said.failed));
                else this.waits.get(said.id)?.done(said.done);
            });
        });
    }

    /** The extension sends a picture to its page. The last one counts. */
    private async draws(): Promise<void> {
        const { shown, picture } = this;
        if (shown && picture !== null) await shown.evaluate((message) => { window.postMessage(message, "*"); }, picture).catch(() => undefined);
    }

    private async shows(files: string, ahead: number): Promise<void> {
        this.browser = await chromium.launch({ headless: true });
        const context = await this.browser.newContext({ viewport: { width: 300, height: 700 } });
        context.setDefaultTimeout(ANSWERS_WITHIN_MS);
        // Nothing here leads anywhere else.
        await context.route("**/*", (route) => route.abort());
        await context.route(`${FILES}/**`, (route) => {
            const name = path.basename(new URL(route.request().url()).pathname);
            const body = this.document.replace("<head>", `<head><style>${STYLE}</style>`);
            return name === "index.html" ? route.fulfill({ contentType: "text/html", body }) : route.fulfill({ path: path.join(files, name) });
        });
        await context.exposeFunction("toTheExtension", (message: unknown) => this.does({ does: "panel", message }));
        await context.addInitScript(playTime, ahead);
        await context.addInitScript(asInVSCode, THEMES["Dark 2026"]);
        const page = await context.newPage();
        page.on("pageerror", ({ message }) => { this.complaints.push(`panel: ${message}`); });
        await page.goto(`${FILES}/index.html`);
        this.shown = page;
        // The page says that it is ready, and gets its picture for that.
        await this.draws();
    }
}

/** Runs in the panel before its own script. */
function asInVSCode({ body, colours }: { readonly body: string; readonly colours: Readonly<Record<string, string>> }): void {
    const there = globalThis as typeof globalThis & { toTheExtension: (message: unknown) => Promise<unknown> };
    Object.assign(globalThis, { acquireVsCodeApi: () => ({ postMessage: (message: unknown) => { void there.toTheExtension(message); } }) });
    document.addEventListener("DOMContentLoaded", () => {
        const { style } = document.documentElement;
        const all = { ...colours, "editor-foreground": colours.foreground, "font-family": "-apple-system, sans-serif", "font-size": "13px", "font-weight": "normal" };
        for (const [name, value] of Object.entries(all)) style.setProperty(`--vscode-${name}`, String(value));
        style.background = "var(--vscode-sideBar-background)";
        document.body.className = body;
    });
}
