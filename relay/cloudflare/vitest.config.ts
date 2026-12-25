import { cloudflareTest } from "@cloudflare/vitest-plugin";
import { defineConfig, type Plugin } from "vitest/config";
import { BUGS } from "./test/bugs.ts";

const PLANTED = /\?bug=(.+)$/;

/** Serves `../src/relay.ts?bug=<name>`: the port with one mistake put into it. */
function plantedBugs(): Plugin {
    return {
        name: "planted-bugs",
        enforce: "pre",
        async resolveId(source, importer) {
            // Whatever a spoiled module imports comes along as a copy, since the
            // mistake may be in there.
            const [query] = PLANTED.exec(importer ?? "") ?? [];
            if (query === undefined || !source.startsWith("./")) {
                return null;
            }
            const found = await this.resolve(source, importer?.replace(PLANTED, ""));
            return found && found.id + query;
        },
        transform(code, id) {
            const name = PLANTED.exec(id)?.[1];
            if (name === undefined) {
                return null;
            }
            const bug = BUGS[decodeURIComponent(name)];
            if (bug === undefined || !id.includes(`/src/${bug.file}.ts?`)) {
                return null;
            }
            if (code.split(bug.right).length !== 2) {
                throw new Error(`${bug.file}.ts no longer contains: ${bug.right}`);
            }
            return code.replace(bug.right, () => bug.wrong);
        },
    };
}

const relay = cloudflareTest({
    wrangler: { configPath: "./wrangler.jsonc" },
    miniflare: { bindings: { DOOR_KEY: "a key for these tests only" } },
});

export default defineConfig({
    plugins: [plantedBugs(), relay],
    test: { include: ["test/**/*.test.ts"], testTimeout: 60_000 },
});
