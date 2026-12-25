/**
 * Builds the extension.
 *
 *     node build.mjs            the release, for Chrome and for Edge
 *     node build.mjs --watch    build/chrome-mv3-dev, again after every change
 *     node build.mjs --test     build/test, which talks to other ports and to
 *                               another native host, so that no test can reach
 *                               a Cortex that somebody is using. CORTEX_TEST_PORT
 *                               is the first of the two, if not 19472
 *
 * Chrome wants every content script in one file of its own, so there are three
 * kinds of build: the pages together, the worker, and each content script. What
 * comes out gets one mark; `between/build.ts` says what for.
 */
import { createHash } from "node:crypto";
import { cpSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "vite";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const at = (...parts) => path.join(HERE, ...parts);

/** Where the mark goes in the scripts. It is just as long. */
const NO_MARK = "@".repeat(16);
/** The file beside them. */
const BESIDE = "build.json";

/** The ports of the Cortex that somebody may be using, from `cortex/libs/config/ports.py`. */
const REAL = [9472, 9473];

/** The first of the two ports for tests. The second one follows it. */
function portForTests() {
    const said = process.env.CORTEX_TEST_PORT || "19472", first = Number(said);
    if (!/^\d+$/.test(said) || first < 1024 || first > 65_534) throw new Error(`CORTEX_TEST_PORT is a port that has another one after it, and not "${said}"`);
    if ([first, first + 1].some((port) => REAL.includes(port))) throw new Error(`CORTEX_TEST_PORT=${said} would lead the tests to the Cortex that somebody is using`);
    return first;
}

/** What both the build and the tests have to know about where things are. */
export const shared = (test) => ({
    resolve: {
        alias: {
            "@shared": at("../shared/src"),
            "@countermand": at("../../../packages/countermand/ts/src"),
        },
        // The shared parts have no packages of their own.
        dedupe: ["preact"],
    },
    esbuild: { jsx: "automatic", jsxImportSource: "preact" },
    define: { APART: JSON.stringify(test ? portForTests() : 0), BUILD: JSON.stringify(NO_MARK) },
});

const PAGES = ["popup", "newtab", "setup", "away"];
/** What only one page has: its document, and its folder. */
const OWN = new RegExp(`/pages/(${PAGES.join("|")})[./]`);
const CONTENT = ["reading", "leetcode"];

async function make(out, { watch = false, test = false } = {}) {
    const common = {
        ...shared(test),
        configFile: false,
        logLevel: "warn",
        base: "./",
    };
    rmSync(out, { recursive: true, force: true });
    const output = {
        outDir: out,
        emptyOutDir: false,
        copyPublicDir: false,
        target: "chrome120",
        minify: watch ? false : "esbuild",
        sourcemap: watch ? "inline" : false,
        watch: watch ? {} : null,
        reportCompressedSize: false,
    };
    let mark = "";
    const once = async (config) => {
        const made = await build(config);
        // This one goes on watching. The next one starts when it has settled, or a change in between could get lost.
        if (watch) await new Promise((resolve) => { made.on("event", ({ code }) => {
            if (code === "END" && mark) mark = markAll(out, mark);
            if (code === "END" || code === "ERROR") resolve(undefined);
        }); });
    };
    /** One file that needs no other. */
    const alone = (entry, name, plugins = []) => once({
        ...common,
        root: HERE,
        plugins,
        build: {
            ...output,
            rollupOptions: { input: at(entry), output: { format: "iife", entryFileNames: `${name}.js` } },
        },
    });

    await once({
        ...common,
        root: at("pages"),
        plugins: [paintOnce(), notices()],
        build: {
            ...output,
            assetsInlineLimit: 0,
            modulePreload: { polyfill: false },
            rollupOptions: {
                input: PAGES.map((name) => at("pages", `${name}.html`)),
                output: {
                    entryFileNames: "assets/[name].js",
                    chunkFileNames: "assets/[name].js",
                    assetFileNames: "assets/[name][extname]",
                    // A page is two files: its own, and what more than one is made of. That is compiled once.
                    manualChunks: (id) => (OWN.test(id) ? undefined : "kit"),
                },
            },
        },
    });
    await alone("background.ts", "background", [plainFiles()]);
    for (const name of CONTENT) await alone(`contents/${name}.ts`, name);
    // Whoever plays Cortex in a test listens where this build looks for it.
    mark = markAll(out, NO_MARK, test ? { port: portForTests() } : {});
}

/**
 * A digest of everything that was built, written into every script and into one
 * file beside them, together with the names of all files. The same files always
 * have the same mark. `before` is the mark that some of them may still have,
 * and `more` is whatever else that file has to say.
 */
function markAll(out, before = NO_MARK, more = {}) {
    const files = readdirSync(out, { recursive: true, withFileTypes: true }).filter((one) => one.isFile())
        .map(({ parentPath, name }) => path.relative(out, path.join(parentPath, name))).filter((name) => name !== BESIDE).sort();
    const scripts = files.filter((name) => name.endsWith(".js")).map((name) => [name, readFileSync(path.join(out, name), "utf8").replaceAll(before, NO_MARK)]);
    const contents = new Map(scripts);
    const digest = createHash("sha256");
    for (const name of files) digest.update(`${name}\n`).update(contents.get(name) ?? readFileSync(path.join(out, name)));
    const mark = digest.digest("hex").slice(0, NO_MARK.length);
    for (const [name, text] of scripts) if (text.includes(NO_MARK)) writeFileSync(path.join(out, name), text.replaceAll(NO_MARK, mark));
    writeFileSync(path.join(out, BESIDE), `${JSON.stringify({ build: mark, files, ...more })}\n`);
    return mark;
}

/** A page is painted when it is finished and not before: once its script has run, and with its typeface. */
function paintOnce() {
    return {
        name: "paint-once",
        transformIndexHtml: {
            order: "post",
            handler: (html, { bundle = {} }) => ({
                html: html.replace('<script type="module" crossorigin', '<script type="module" blocking="render"'),
                tags: Object.keys(bundle).filter((file) => file.endsWith(".woff2")).map((file) => ({
                    tag: "link", injectTo: "head",
                    attrs: { rel: "preload", href: `./${file}`, as: "font", type: "font/woff2", crossorigin: true },
                })),
            }),
        },
    };
}

/** The licences of everything that was built into the pages. A script does not keep them when it is made small. */
function notices() {
    return {
        name: "notices",
        generateBundle(_, bundle) {
            const files = Object.values(bundle).flatMap(({ modules = {} }) => Object.keys(modules));
            const folders = new Set(files.flatMap((file) => /^\/.*node_modules\/(?:@[^/]+\/)?[^/]+/.exec(file)?.[0] ?? []));
            const source = [...folders].sort().map((folder) => {
                const { name, version } = JSON.parse(readFileSync(path.join(folder, "package.json"), "utf8"));
                const licence = readdirSync(folder).find((file) => /^licen[cs]e/i.test(file));
                if (!licence) throw new Error(`${name} comes without a licence`);
                return `${name} ${version}\n\n${readFileSync(path.join(folder, licence), "utf8").trim()}\n`;
            }).join(`\n${"-".repeat(72)}\n\n`);
            this.emitFile({ type: "asset", fileName: "assets/NOTICES.txt", source });
        },
    };
}

/** The files nothing has to be done to. */
function plainFiles() {
    const files = {
        "manifest.json": () => {
            const { version, description } = JSON.parse(readFileSync(at("package.json"), "utf8"));
            const manifest = JSON.parse(readFileSync(at("manifest.json"), "utf8"));
            return `${JSON.stringify({ ...manifest, version, description }, null, 2)}\n`;
        },
        ...Object.fromEntries(["16", "32", "48", "128", "paused-16", "paused-32"].map((name) => (
            [`icons/${name}.png`, () => readFileSync(at("assets", `${name}.png`))]
        ))),
        "assets/OFL.txt": () => readFileSync(at("../shared/src/ui/fonts/OFL.txt")),
    };
    return {
        name: "plain-files",
        buildStart() {
            this.addWatchFile(at("manifest.json"));
            this.addWatchFile(at("package.json"));
        },
        generateBundle() {
            for (const [fileName, source] of Object.entries(files)) {
                this.emitFile({ type: "asset", fileName, source: source() });
            }
        },
    };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
    if (process.argv.includes("--watch")) {
        await make(at("build/chrome-mv3-dev"), { watch: true });
        console.log("The extension is in build/chrome-mv3-dev, and follows every change from here on.");
    } else if (process.argv.includes("--test")) {
        await make(at("build/test"), { test: true });
    } else {
        await make(at("build/chrome-mv3-prod"));
        // Both browsers run the very same files. Which one it is, the worker asks at run time.
        rmSync(at("build/edge-mv3-prod"), { recursive: true, force: true });
        cpSync(at("build/chrome-mv3-prod"), at("build/edge-mv3-prod"), { recursive: true });
    }
}
