import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

const at = (path: string): string => fileURLToPath(new URL(path, import.meta.url));

export default defineConfig({
    resolve: {
        alias: {
            "@countermand": at("./src"),
            "@shared": at("../../../cortex/apps/shared/src"),
        },
    },
    test: { include: ["test/**/*.test.ts"] },
});
