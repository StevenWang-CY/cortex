import { defineConfig } from "vitest/config";
import { shared } from "./build.mjs";

const { resolve, esbuild, define } = shared(true);

export default defineConfig({
    resolve,
    esbuild: { ...esbuild, jsx: "automatic" },
    define,
    test: {
        // The documents in `contracts/views.json` were written for this place.
        env: { TZ: "Europe/Berlin" },
        projects: [
            {
                // The worker has no document.
                extends: true,
                test: { name: "worker", include: ["tests/worker/**/*.spec.ts"], environment: "node", restoreMocks: true, unstubGlobals: true },
            },
            {
                // Our pages, and the scripts on other people's.
                extends: true,
                test: { name: "pages", include: ["tests/pages/**/*.spec.{ts,tsx}"], environment: "jsdom", restoreMocks: true, unstubGlobals: true },
            },
            {
                // Real Chromium, a throwaway profile, and a Cortex that is only pretended.
                extends: true,
                test: {
                    name: "browser", include: ["tests/browser/**/*.spec.ts"], environment: "node",
                    fileParallelism: false, testTimeout: 45_000, hookTimeout: 90_000,
                },
            },
        ],
    },
});
