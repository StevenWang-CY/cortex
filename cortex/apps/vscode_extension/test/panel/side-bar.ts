/** The built panel in a real Chromium, the way VS Code shows it: its document and its content rules, in VS Code's style and colours. */
import path from "node:path";
import { fileURLToPath } from "node:url";
import { type Browser, type BrowserContext, chromium, type Frame, type Locator, type Page } from "playwright-core";
import views from "../../../../../contracts/views.json";
import type { Press } from "../../src/panel/between";
import { Panel } from "../../src/panel/panel";
import { JUST_NOW_MS } from "@shared/ui/once";
import type { Snapshot } from "../../src/snapshot";
import { Uri } from "../editor/shapes";
import { SideBarView } from "../editor/webview";
import { STYLE, type ThemeName, THEMES } from "./themes";

const BUILT = path.join(path.dirname(fileURLToPath(import.meta.url)), "../../out/panel");
/** Where the model of VS Code says that the page's files are. */
const FILES = "https://files.example/panel";
/** The moment the contract is about. Later than that its suggestions are over. */
const NOW = views.day["two Macs"].table.now;
/** A window around it, from another place, with a text somebody is writing. */
const WINDOW = "https://editor.example/";

interface Look {
    readonly theme?: ThemeName;
    readonly width?: number;
    readonly height?: number;
    /** VS Code is asked to let nothing move. */
    readonly still?: boolean;
    /** With the editor beside it. */
    readonly beside?: boolean;
}

export class SideBar {
    private readonly contexts: BrowserContext[] = [];

    private constructor(private readonly browser: Browser) {}

    static async open(): Promise<SideBar> {
        return new SideBar(await chromium.launch({ headless: true }));
    }

    /** Open the panel. It has nothing to draw yet. */
    async show({ theme = "Dark 2026", width = 300, height = 700, still = false, beside = false }: Look = {}): Promise<Shown> {
        const context = await this.browser.newContext({ viewport: { width, height }, deviceScaleFactor: 2, colorScheme: theme.includes("Dark") ? "light" : "dark" });
        this.contexts.push(context);
        context.setDefaultTimeout(10_000);
        await context.route(`${FILES}/**`, (route) => {
            const name = path.basename(new URL(route.request().url()).pathname);
            return name === "index.html" ? route.fulfill({ contentType: "text/html", body: documentOf() }) : route.fulfill({ path: path.join(BUILT, name) });
        });
        await context.route(WINDOW, (route) => route.fulfill({
            contentType: "text/html", body: `<textarea aria-label="text"></textarea><iframe src="${FILES}/index.html" width="280" height="500"></iframe>`,
        }));
        const { body, colours } = THEMES[theme];
        await context.addInitScript(pretend, { body: `${body}${still ? " vscode-reduce-motion" : ""}`, colours, now: NOW });
        const page = await context.newPage(), problems: string[] = [];
        page.on("pageerror", (error) => problems.push(error.message));
        page.on("console", (message) => { if (message.type() === "error") problems.push(message.text()); });
        await page.goto(beside ? WINDOW : `${FILES}/index.html`);
        const [frame = page.mainFrame()] = page.frames().filter((one) => one.url().startsWith(FILES));
        return new Shown(page, frame, problems);
    }

    /** Close every panel that was shown so far. */
    async clear(): Promise<void> {
        for (const context of this.contexts.splice(0)) await context.close();
    }

    async close(): Promise<void> {
        await this.browser.close();
    }
}

export class Shown {
    /** `page` is the window, `frame` the panel in it, and `problems` whatever they complain about, also about the content rules. */
    constructor(readonly page: Page, readonly frame: Frame, readonly problems: readonly string[]) {}

    /** The extension sends a picture. Nothing of the last one is left. */
    async draw(snapshot: Snapshot, presses: readonly string[] = []): Promise<void> {
        await this.send({ standing: "looking", day: null, suggestion: null });
        await this.send(snapshot);
        for (const press of presses) await this.press(press);
        await this.frame.evaluate(() => document.fonts.ready.then(() => undefined));
    }

    /** They see it, and then they press it. */
    async press(name: string): Promise<void> {
        await this.button(name).waitFor();
        await this.look();
        await this.button(name).click();
    }

    button(name: string): Locator {
        return this.frame.getByRole("button", { name, exact: true });
    }

    /** Time to see what is there. Before that nothing can be pressed that has only just come. */
    look(): Promise<void> {
        return this.page.waitForTimeout(JUST_NOW_MS + 50);
    }

    send(snapshot: Snapshot): Promise<void> {
        return this.frame.evaluate((picture) => {
            window.postMessage(picture, "*");
            return new Promise<void>((resolve) => { setTimeout(resolve); });
        }, { type: "picture" as const, snapshot });
    }

    /** What was pressed. */
    told(): Promise<Press[]> {
        return this.frame.evaluate(() => (globalThis as unknown as { told: Press[] }).told.filter(({ type }) => type !== "ready"));
    }
}

/** What the extension gives to VS Code, with the style VS Code puts before it. */
function documentOf(): string {
    const side = new SideBarView();
    new Panel(Uri.file("/panel") as never, () => up(views.day["two Macs"]), () => undefined, () => undefined).resolveWebviewView(side.view);
    return String(side.documents[0]).replace("<head>", `<head><style>${STYLE}</style>`);
}

/** Runs in the panel, before its own script. */
function pretend({ body, colours, now }: { body: string; colours: Readonly<Record<string, string>>; now: number }): void {
    if (location.hostname === "editor.example") return;
    // What time it is stands still. How long something takes is counted as ever.
    Date.now = () => now;
    const told: unknown[] = [];
    Object.assign(globalThis, { told, acquireVsCodeApi: () => ({ postMessage: (message: unknown) => { told.push(message); } }) });
    document.addEventListener("DOMContentLoaded", () => {
        const { style } = document.documentElement;
        const all = { ...colours, "editor-foreground": colours.foreground, "font-family": "-apple-system, BlinkMacSystemFont, sans-serif", "font-size": "13px", "font-weight": "normal" };
        for (const [name, value] of Object.entries(all)) style.setProperty(`--vscode-${name}`, String(value));
        // The side bar's colour is behind the page, not in it.
        style.background = "var(--vscode-sideBar-background)";
        document.body.className = body;
    });
}

// -- every state there is ------------------------------------------------------------

export function up(day: unknown, suggestion: unknown = null): Snapshot {
    return { standing: "up", day: day as Snapshot["day"], suggestion: suggestion as Snapshot["suggestion"] };
}

export interface State {
    readonly name: string;
    readonly snapshot: Snapshot;
    /** What somebody has pressed since. */
    readonly presses?: readonly string[];
}

const DAY = views.day["two Macs"], PROPOSED = views.suggestion.proposed;
const [ROW] = DAY.pick_up;
/** The button that shows the reasons. */
const WHY = String(PROPOSED.asides.find(({ act }) => act === "why")?.label);
const TEST = "test_parser_handles_empty_lines_without_crashing", FILE = "cortex/services/presentation/suggestion_transactions.py";
const ADDRESS = "documentation.internal-services.example-corporation.co.uk:8443", GERMAN = "Rechtsschutzversicherungsgesellschaftenabrechnungsprüfung";

export const STATES: readonly State[] = [
    ...Object.entries(views.day).map(([name, day]) => ({ name, snapshot: up(day) })),
    ...Object.entries(views.suggestion).map(([name, suggestion]) => ({ name: `suggestion, ${name}`, snapshot: up(DAY, suggestion) })),
    ...(["starting", "down", "missing", "refused", "outdated"] as const).map((standing) => ({ name: `Cortex is ${standing}`, snapshot: { standing, day: null, suggestion: null } })),
    { name: "choosing a pause", snapshot: up(DAY), presses: ["Pause"] },
    { name: "choosing a pause beside a suggestion", snapshot: up(DAY, PROPOSED), presses: ["Pause"] },
    { name: "suggestion, with its reasons", snapshot: up(DAY, PROPOSED), presses: [WHY] },
    // Real names are longer than those in the contract.
    { name: "long names in a suggestion", presses: [WHY], snapshot: up(DAY, {
        ...PROPOSED, title: `${GERMAN}, neun Mal.`, text: `The assertion in ${TEST} has failed nine times in ten minutes.`,
        steps: [{ id: "a", text: `Open https://${ADDRESS}/a/very/long/path/without/any/space`, where: ADDRESS, state: "proposed" }, { id: "b", text: `Show ${FILE}, line 212`, where: "VS Code", state: "proposed" }],
        why: [`The error is in ${FILE}, line 212.`],
    }) },
    { name: "long names on the day", snapshot: up({
        ...DAY, title: GERMAN, detail: `One hour nineteen on it, in ${FILE}.`,
        pick_up: [{ ...ROW, id: "a", title: `https://${ADDRESS}/a/very/long/path`, detail: ADDRESS }, { ...ROW, id: "b", title: "x", detail: "", note: "Christopher’s sixteen-inch MacBook Pro isn’t connected, so this can’t be opened here." }],
    }) },
    { name: "Chinese words in a suggestion", presses: [WHY], snapshot: up(DAY, {
        ...PROPOSED, title: "同一个错误，十分钟内出现了九次。", text: "解析器在读到空行的时候停了下来，而测试期望它继续往下读。",
        steps: [{ id: "a", text: "打开 Python 文档里关于字符串分割方法的那一页说明", where: "docs.python.org", state: "proposed" }], why: ["在过去的十分钟里，同一个错误出现了九次，而且每次都在同一行。"],
    }) },
];

export function named(name: string): State {
    const state = STATES.find((one) => one.name === name);
    if (!state) throw new Error(`there is no state '${name}'`);
    return state;
}
