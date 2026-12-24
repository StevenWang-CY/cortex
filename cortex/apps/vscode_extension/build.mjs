/**
 * Builds what the editor runs.
 *
 *     node build.mjs            the release
 *     node build.mjs --watch    again after every change
 *
 * The extension runs in the editor's own Node, the panel in a page beside the
 * code, so each is one file without any packages next to it.
 */
import { copyFileSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import * as esbuild from "esbuild";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const at = (...parts) => path.join(HERE, ...parts);
const watch = process.argv.includes("--watch");

const common = {
    absWorkingDir: HERE,
    // Knows where the shared parts are, and that they find Preact here.
    tsconfig: at("tsconfig.json"),
    bundle: true,
    metafile: true,
    sourcemap: watch ? "inline" : false,
    logLevel: "warning",
};

const extension = {
    ...common,
    entryPoints: [at("src/extension.ts")],
    outfile: at("out/extension.js"),
    platform: "node",
    format: "cjs",
    target: "node22",
    // `ws` runs without the last two, and asks for them politely.
    external: ["vscode", "bufferutil", "utf-8-validate"],
};

const panel = {
    ...common,
    entryPoints: [at("src/panel/main.tsx")],
    outfile: at("out/panel/panel.js"),
    platform: "browser",
    format: "iife",
    target: "chrome140",
    minify: !watch,
    loader: { ".woff": "file", ".woff2": "file" },
    assetNames: "[name]",
};

/** The licences of everything that was built in. */
function notices(...builds) {
    const files = builds.flatMap(({ metafile }) => Object.keys(metafile.inputs));
    const packages = new Set(files.flatMap((file) => /node_modules\/((?:@[^/]+\/)?[^/]+)\//.exec(file)?.[1] ?? []));
    return [...packages].sort().map((name) => {
        const folder = at("node_modules", name);
        const { version } = JSON.parse(readFileSync(path.join(folder, "package.json"), "utf8"));
        const licence = readdirSync(folder).find((file) => /^licen[cs]e/i.test(file));
        if (!licence) throw new Error(`${name} comes without a licence`);
        return `${name} ${version}\n\n${readFileSync(path.join(folder, licence), "utf8").trim()}\n`;
    }).join(`\n${"-".repeat(72)}\n\n`);
}

rmSync(at("out"), { recursive: true, force: true });
mkdirSync(at("out/panel"), { recursive: true });
// The same mark as on every other product of Cortex, in one colour.
copyFileSync(at("../../assets/icons/editor/cortex.svg"), at("out/cortex.svg"));
copyFileSync(at("../shared/src/ui/fonts/OFL.txt"), at("out/panel/OFL.txt"));
if (watch) {
    for (const options of [extension, panel]) await (await esbuild.context(options)).watch();
} else {
    writeFileSync(at("out/NOTICES.txt"), notices(await esbuild.build(extension), await esbuild.build(panel)));
}
