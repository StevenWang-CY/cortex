/**
 * A real browser with the extension in it as people have it: loaded from a
 * folder, into a profile, with a native host beside it. It can be quit and
 * started again. The profile is its home as well, so it finds nothing of whoever
 * runs the tests, and it is thrown away.
 *
 * It is Playwright's Chromium, or the one that `named` allows: the Chrome people
 * have takes an extension only from its own page or over the pipe, so that is the
 * way for both.
 */
import { type ChildProcess, spawn, spawnSync } from "node:child_process";
import { chmodSync, copyFileSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer, type Server } from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { type Browser as Playwright, type BrowserContext, chromium, type Page } from "playwright-core";
import { JUST_NOW_MS } from "@shared/ui/once";
import { ID } from "./chrome";
import type { Cortex } from "./cortex";
import { newFolder, throwAway } from "./folder";
import { Pipe } from "./pipe";
import { named } from "./program";
import type { Web } from "./web";

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const BUILT = path.join(HERE, "../../build/test");
const STEP_MS = 10_000;

const FLAGS = [
    "--headless=new", "--no-first-run", "--no-default-browser-check", "--use-mock-keychain", "--password-store=basic",
    // Without a screen of its own it makes up one that is lower than any Mac's.
    "--screen-info={1440x900}", "--window-size=1280,860",
    // It asks nobody for anything, and shows nothing it was not asked for.
    "--disable-sync", "--disable-component-update", "--disable-background-networking", "--disable-search-engine-choice-screen", "--disable-features=HttpsUpgrades,OptimizationHints,MediaRouter",
    // Without the experiments that only a test build has. One of them draws at the pace of the real display, and so nothing at all while that sleeps.
    "--disable-field-trial-config",
    // Where the system has no sandbox for it, it does without one.
    ...(process.platform === "linux" ? ["--no-sandbox"] : []),
];

export const sleep = (milliseconds: number): Promise<void> => new Promise((resolve) => { setTimeout(resolve, milliseconds); });

/** Look again and again until there is something, but not for ever. An error means that there is nothing yet, and the last one is told. */
async function until<Found>(what: string, look: () => Promise<Found | undefined | false> | Found | undefined | false): Promise<Found> {
    const end = Date.now() + STEP_MS;
    for (;;) {
        let why: unknown;
        const found = await Promise.resolve().then(look).catch((error: unknown) => { why = error; return undefined; });
        if (found !== undefined && found !== false) return found;
        if (Date.now() > end) throw new Error(what, { cause: why });
        await sleep(40);
    }
}

// -- what a person does on a page, and sees there

/** They see it, and then they press it. What has only just come cannot be pressed, nor what has moved or says something else since. */
export async function press(page: Page, name: string | RegExp, kind: "button" | "link" = "button"): Promise<void> {
    const one = page.getByRole(kind, { name, exact: true }), look = async (): Promise<string> => JSON.stringify([await one.boundingBox(), await one.textContent()]);
    await one.waitFor();
    for (let seen = "", now = await look(); now !== seen; now = await look()) {
        seen = now;
        await sleep(JUST_NOW_MS + 50);
    }
    await one.click();
}
export const says = (page: Page, words: string | RegExp): Promise<void> => page.getByText(words).first().waitFor();
/** The browser shows this page. One that it had kept whole does not load a second time. */
export const arrives = (page: Page, address: string | RegExp): Promise<void> => page.waitForURL(address, { waitUntil: "commit" });
export const back = (page: Page): Promise<unknown> => page.goBack({ waitUntil: "commit" });
export const textOf = (page: Page): Promise<string> => page.locator("#app").innerText();
export const buttonsOn = (page: Page): Promise<string[]> => page.getByRole("button").allInnerTexts();

/** Whoever has the key, and whom the native host starts and ends. */
type Door = Pick<Cortex, "key" | "running" | "start" | "stop">;

interface Options {
    readonly cortex: Door;
    readonly web: Web;
    /** Without it, the app has never introduced itself to this browser. */
    readonly linked?: boolean;
    readonly extension?: string;
    /** Whoever has a mouse sees scrollbars that take room. macOS is told so for this program alone. */
    readonly hasMouse?: boolean;
    /**
     * The profile keeps the extension for the next start, and the page that opens by itself
     * after the installation is gone. Without a screen, Chromium takes its window for hidden
     * once a page of an extension was open in it. From then on `lastAccessed` of its tabs
     * stays as it is, whoever goes there. Only `onActivated` still tells of a visit.
     */
    readonly kept?: boolean;
}

export class Browser {
    readonly folder = newFolder("browser");
    /** What the native host was asked. */
    readonly asked: string[] = [];
    /** Whether the native host can start Cortex. */
    launches = true;
    /** The name the browser has given to the extension. */
    id = ID;
    private host: Server | null = null;
    private process: ChildProcess | null = null;
    private pipe: Pipe | null = null;
    private playwright: Playwright | null = null;

    private constructor(private readonly cortex: Door, private readonly web: Web) {}

    static async open({ cortex, web, linked = true, extension = BUILT, kept = false, hasMouse = false }: Options): Promise<Browser> {
        if (!existsSync(path.join(extension, "manifest.json"))) throw new Error("build the extension for tests first: node build.mjs --test");
        for (let chances = 2; ; chances -= 1) {
            const browser = new Browser(cortex, web);
            let up = false;
            try {
                if (linked) await browser.introduce();
                // The browser takes the second word for an address as well, and opens a page that is nowhere.
                await browser.launch(hasMouse ? ["-AppleShowScrollBars", "Always"] : ["about:blank"]);
                const manager = await browser.manager();
                up = true;
                await browser.install(manager, extension, kept);
                await browser.watch();
                return browser;
            } catch (error) {
                await browser.close();
                // On a busy machine a browser hangs at its start now and then. Nothing of ours is in it yet, so another one may try.
                if (up || chances === 1) throw error;
            }
        }
    }

    // -- its life --------------------------------------------------------------------

    /** As if somebody chose Quit. */
    async quit(): Promise<void> {
        const { process, pipe } = this;
        if (process?.exitCode !== null) return;
        const gone = new Promise((resolve) => { process.once("exit", resolve); });
        await this.leave();
        if (pipe) pipe.tell("Browser.close");
        else process.kill();
        await Promise.race([gone, sleep(STEP_MS / 2)]);
        if (process.exitCode === null && process.signalCode === null) {
            // When a browser hangs at its start, a child of it may hang as well. Nobody else would ever end that one.
            spawnSync("pkill", ["-KILL", "-P", String(process.pid)]);
            process.kill("SIGKILL");
        }
        await gone;
    }

    /** With the pages of the last time, if nothing else is said. */
    async start(...pages: readonly string[]): Promise<void> {
        await this.launch(pages.length > 0 ? pages : ["--restore-last-session"]);
        await this.watch();
    }

    /** Chrome never puts a worker to sleep while a debugger is looking, so what one does by itself is only seen from outside. */
    async startUnwatched(...pages: readonly string[]): Promise<void> {
        await this.launch(pages, false);
    }

    /** Nobody looks at its pages any more. */
    async leave(): Promise<void> {
        await this.playwright?.close().catch(() => undefined);
        this.playwright = null;
    }

    async watch(): Promise<void> {
        this.playwright = await chromium.connectOverCDP(`http://127.0.0.1:${await this.port()}`);
        this.context.setDefaultTimeout(STEP_MS);
    }

    async close(): Promise<void> {
        await this.quit();
        this.host?.closeAllConnections();
        await new Promise((resolve) => (this.host ? this.host.close(resolve) : resolve(undefined)));
        await throwAway(this.folder);
    }

    /** Chrome puts the worker to sleep whenever it likes. */
    async sleep(): Promise<void> {
        const page = await this.context.newPage();
        const session = await this.context.newCDPSession(page);
        await session.send("ServiceWorker.enable");
        await session.send("ServiceWorker.stopAllWorkers");
        await page.close();
    }

    // -- its pages ---------------------------------------------------------------------

    get context(): BrowserContext {
        const [context] = this.playwright?.contexts() ?? [];
        if (!context) throw new Error("nobody is looking at this browser");
        return context;
    }

    get pages(): readonly Page[] { return this.context.pages(); }

    /** One of the extension's pages, or any other. */
    async page(where: string): Promise<Page> {
        const page = await this.context.newPage();
        await page.goto(where.includes(":") ? where : `chrome-extension://${this.id}/${where}`);
        return page;
    }

    /**
     * A new tab, as Command-T opens it. Chrome shows its bookmarks above a new tab
     * and nowhere else, so a page that only goes there loses some of its height on
     * the way, and that is not how anybody gets there.
     */
    async newTab(): Promise<Page> {
        const [page] = await Promise.all([this.context.waitForEvent("page"), this.pipe?.ask("Target.createTarget", { url: "chrome://newtab/" })]);
        await arrives(page, /newtab\.html/);
        return page;
    }

    /** The page that opens by itself after the installation comes to the front when it likes. */
    async setup(): Promise<Page> {
        return until("the page that explains did not open", () => this.pages.find((page) => page.url().endsWith("/setup.html")));
    }

    /** What the browser itself says about its tabs. */
    async tabs(): Promise<readonly { readonly id: number; readonly url: string; readonly active: boolean }[]> {
        // A worker that has only just begun may not be known to the browser yet.
        return until("the browser does not say which tabs there are", () => this.worker(`chrome.tabs.query({}).then((tabs) => tabs.map(({ id, url, pendingUrl, active }) => ({ id, url: url || pendingUrl, active })))`)) as never;
    }

    async urls(): Promise<readonly string[]> { return (await this.tabs()).map(({ url }) => url); }

    /** Say something in the worker, whichever is there now. */
    async worker(expression: string): Promise<unknown> {
        const { pipe } = this;
        if (!pipe) throw new Error("nobody can speak to this browser");
        const worker = await until("the worker does not answer", async () => {
            const name = await this.whichWorker();
            // In its first moment it does not know the browser yet.
            return await pipe.inside(name, "globalThis.chrome?.storage !== undefined") === true && name;
        });
        return pipe.inside(worker, expression);
    }

    /**
     * The browser's own name for the worker that is there. While it loads an
     * extension anew there may be none, or two. And of one that was ended before it
     * had quite begun, the name may stay for good. That one answers nobody.
     */
    async whichWorker(): Promise<string> {
        return until("the extension has no worker", async () => {
            const { pipe } = this;
            const named = (await pipe?.targets() ?? []).filter(({ type, url }) => type === "service_worker" && url.includes(this.id));
            const answers = await Promise.all(named.map(async ({ targetId }) => named.length === 1 || await pipe?.answers(targetId)));
            const [one, another] = named.filter((_, index) => answers[index]);
            return another ? undefined : one?.targetId;
        });
    }

    /**
     * The extension loads itself anew, as after an update. Until another worker has come nobody speaks to the last
     * one: that would keep it, and the browser does not know it any more.
     */
    async loadsAnew(): Promise<void> {
        const before = await this.whichWorker();
        await this.worker("setTimeout(() => chrome.runtime.reload(), 50)");
        await until("no other worker has come", async () => await this.whichWorker() !== before);
    }

    /**
     * Everything one could read on a page while this time goes by, from the moment
     * the page is there. It is looked at as often as the browser answers.
     */
    async readsOn(part: string, milliseconds: number): Promise<readonly string[]> {
        const seen = new Set<string>(), end = Date.now() + milliseconds;
        while (Date.now() < end) {
            const page = (await this.pipe?.targets())?.find(({ type, url }) => type === "page" && url.includes(part));
            if (!page) { await sleep(5); continue; }
            const text = await this.pipe?.inside(page.targetId, "document.body?.innerText ?? ''").catch(() => "");
            seen.add(String(text));
        }
        return [...seen];
    }

    /** What the extension keeps on this disk. */
    async kept(name: string): Promise<unknown> { return this.worker(`chrome.storage.local.get("${name}").then((found) => found["${name}"])`); }
    async snapshot(): Promise<Record<string, unknown> | undefined> { return await this.worker(`chrome.storage.session.get("ui").then(({ ui }) => ui)`) as never; }

    /** Wait until the worker has found out where Cortex stands. */
    async finds(link: string): Promise<void> {
        await until(`Cortex is not ${link}`, async () => (await this.snapshot())?.link === link);
    }

    /** Where the browser can be spoken to by anybody. */
    async port(): Promise<number> {
        const file = path.join(this.folder, "DevToolsActivePort");
        return until("the browser did not start", () => Number(readFileSync(file, "utf8").split("\n")[0]) || undefined);
    }

    // -- how it gets there ------------------------------------------------------------------

    private async launch(more: readonly string[], watched = true): Promise<void> {
        rmSync(path.join(this.folder, "DevToolsActivePort"), { force: true });
        const pipes = watched ? ["pipe", "pipe"] as const : [];
        this.process = spawn(named() ?? chromium.executablePath(), [
            ...FLAGS, ...this.web.flags, `--user-data-dir=${this.folder}`,
            ...(watched ? ["--remote-debugging-pipe", "--remote-debugging-port=0", "--enable-unsafe-extension-debugging"] : []), ...more,
        ], { stdio: ["ignore", "ignore", "ignore", ...pipes], env: { ...process.env, HOME: this.folder, CFFIXED_USER_HOME: this.folder } });
        this.pipe = watched ? new Pipe(this.process) : null;
        await this.pipe?.ask("Browser.getVersion");
    }

    /** The browser's own page where a person sees to their extensions. */
    private async manager(): Promise<string> {
        const target = String((await this.pipe?.ask("Target.createTarget", { url: "chrome://extensions/" }))?.targetId);
        await until("the browser does not show its extensions", async () => await this.pipe?.inside(target, "globalThis.chrome?.developerPrivate !== undefined") === true);
        return target;
    }

    /** "Load unpacked", as a person does it on that page. */
    private async install(targetId: string, extension: string, kept: boolean): Promise<void> {
        const pipe = this.pipe;
        if (!pipe) throw new Error("nobody can speak to this browser");
        const manager = (expression: string) => pipe.inside(targetId, expression);
        await manager("chrome.developerPrivate.updateProfileConfiguration({ inDeveloperMode: true })");
        const { id } = await pipe.ask("Extensions.loadUnpacked", { path: extension });
        this.id = String(id);
        const first = await this.whichWorker();
        // Only what was loaded from that page itself is still there the next time.
        if (kept) {
            await manager(`chrome.developerPrivate.reload("${this.id}", { failQuietly: true })`);
            // It goes through several workers then. The one that stays is the last.
            for (let latest = first, times = 0; times < 10; await sleep(50)) {
                const now = await this.whichWorker();
                times = now === latest && now !== first ? times + 1 : 0;
                latest = now;
            }
        }
        await pipe.ask("Target.closeTarget", { targetId });
    }

    /**
     * What the app does when somebody presses "Connect": it puts a small program
     * where the browser looks for it. All of it has to lie in the profile, because
     * macOS asks the person before a program started by a browser may read their
     * Desktop or their documents, where this repository may be.
     */
    async introduce(): Promise<void> {
        const host = this.host = createServer((request, response) => {
            let body = "";
            request.on("data", (part) => { body += part; });
            request.on("end", () => { void this.answer(body).then((answer) => { response.end(JSON.stringify(answer)); }); });
        });
        await new Promise<void>((resolve) => { host.listen(0, "127.0.0.1", resolve); });
        const { port } = host.address() as { port: number };
        const program = path.join(this.folder, "native-host");
        copyFileSync(path.join(HERE, "native-host.mjs"), `${program}.mjs`);
        writeFileSync(program, `#!/bin/sh\nexec "${process.execPath}" "${program}.mjs" ${port}\n`);
        chmodSync(program, 0o755);
        mkdirSync(path.join(this.folder, "NativeMessagingHosts"), { recursive: true });
        writeFileSync(path.join(this.folder, "NativeMessagingHosts", "com.cortex.launcher.test.json"), JSON.stringify({
            name: "com.cortex.launcher.test", description: "For tests", path: program, type: "stdio", allowed_origins: [`chrome-extension://${ID}/`],
        }));
    }

    private async answer(body: string): Promise<object> {
        const { cortex } = this;
        const { command } = JSON.parse(body) as { command: string };
        this.asked.push(command);
        if (command === "get_key") return { command, status: "ok", key: cortex.key };
        if (command === "raise_dashboard") return { command, status: "ok", http_status: 200 };
        if (command === "launch") {
            if (!this.launches) return { command, status: "error", error: "Cortex.app is not in the Applications folder" };
            const before = cortex.running;
            await cortex.start();
            return { command, status: before ? "already_running" : "launched" };
        }
        if (command === "stop") {
            await cortex.stop();
            return { command, status: "stopped" };
        }
        return { command: "error", status: "error", error: "unknown_command" };
    }
}
