import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

const at = (place: string): string => fileURLToPath(new URL(place, import.meta.url));

export default defineConfig({
    resolve: {
        alias: {
            "@shared": at("../shared/src"),
            "@countermand": at("../../../packages/countermand/ts/src"),
            // The editor is there only while it runs. The tests bring one of their own.
            vscode: at("./test/editor/vscode.ts"),
        },
        dedupe: ["preact"],
    },
    esbuild: { jsx: "automatic", jsxImportSource: "preact" },
    test: {
        projects: [
            { extends: true, test: { name: "code", include: ["test/*.test.{ts,tsx}"], setupFiles: ["test/home.ts"], testTimeout: 20_000 } },
            // The built panel in a real Chromium: `npm run test:panel`.
            { extends: true, test: { name: "panel", include: ["test/panel/*.test.ts"], testTimeout: 60_000, hookTimeout: 60_000 } },
        ],
    },
});
