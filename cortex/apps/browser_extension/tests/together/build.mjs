/**
 * Builds the two programs that `cortex/tests/together` starts, into build/together.
 *
 *     node build.mjs --test                      the extension, as they load it
 *     (cd ../vscode_extension; node build.mjs)   the panel, as they show it
 *     node tests/together/build.mjs
 */
import { copyFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "vite";
import { shared } from "../../build.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const at = (...parts) => path.join(HERE, ...parts);
const OUT = at("../../build/together"), EDITOR = at("../../../vscode_extension");

/** "Open Cortex" in the editor would open the one that somebody has installed. Here it only says so. */
const nobodyOpensIt = {
    name: "nobody-opens-it",
    load: (id) => (id === path.join(EDITOR, "src/app.ts") ? `
        export const RELEASES = "https://releases.example/";
        export function openApp() { process.stdout.write('{"opens":true}\\n'); return Promise.resolve(true); }
    ` : null),
};

const { resolve, esbuild, define } = shared(true);
await build({
    configFile: false, root: HERE, logLevel: "warn", esbuild, plugins: [nobodyOpensIt],
    // `ws` runs without these two packages as well, and here they are not.
    define: { ...define, "process.env.WS_NO_BUFFER_UTIL": '"1"', "process.env.WS_NO_UTF_8_VALIDATE": '"1"' },
    // The editor is there only while it runs. The tests bring one of their own.
    resolve: { ...resolve, alias: { ...resolve.alias, vscode: path.join(EDITOR, "test/editor/vscode.ts") } },
    ssr: { noExternal: true, external: ["playwright-core", "bufferutil", "utf-8-validate"] },
    build: {
        ssr: true, outDir: OUT, emptyOutDir: true, target: "node22", minify: false, reportCompressedSize: false,
        rollupOptions: {
            input: { surfaces: at("surfaces.ts"), window: path.join(EDITOR, "test/together/window.ts") },
            // Whatever looks for files beside itself finds them.
            output: { format: "es", entryFileNames: "[name].mjs", chunkFileNames: "[name].mjs" },
        },
    },
});
copyFileSync(at("../support/native-host.mjs"), path.join(OUT, "native-host.mjs"));
