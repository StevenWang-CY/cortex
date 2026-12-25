import { readFileSync } from "node:fs";
import { transformWithEsbuild } from "vite";
import { afterEach, describe, expect, it, vi } from "vitest";
import { shared } from "../../build.mjs";
import * as where from "../../worker/where";

const python = (file: string) => readFileSync(new URL(`../../../../${file}`, import.meta.url), "utf8");
/** The ports of the Cortex that somebody may be using. */
const REAL = Object.fromEntries([...python("libs/config/ports.py").matchAll(/^(\w+)(?:: int)? = (\d+)$/gm)].map(([, name = "", port]) => [name, Number(port)]));

/** Where it is found by a build for people or for tests, if the environment names this port. */
async function built(test: boolean, port?: string): Promise<typeof where> {
    vi.stubEnv("CORTEX_TEST_PORT", port);
    const source = readFileSync(new URL("../../worker/where.ts", import.meta.url), "utf8");
    const { code } = await transformWithEsbuild(source, "where.ts", { define: shared(test).define, sourcemap: false });
    return import(`data:text/javascript,${encodeURIComponent(code)}`) as Promise<typeof where>;
}

afterEach(() => { vi.unstubAllEnvs(); });

describe("a build for people", () => {
    it.each([undefined, "35472"])("finds the Cortex they use, whatever the environment says: %s", async (port) => {
        expect({ ...await built(false, port) }).toEqual({ API: `http://127.0.0.1:${REAL.HTTP_API_PORT}`, SOCKET: `ws://127.0.0.1:${REAL.WEBSOCKET_PORT}`, NATIVE_HOST: "com.cortex.launcher" });
    });

    it("asks for the native host under the name the app installs it by", async () => {
        expect(python("scripts/install_native_host.py")).toContain(`"${(await built(false)).NATIVE_HOST}"`);
    });
});

describe("a build for tests", () => {
    it.each([[undefined, 19_472], ["", 19_472], ["35472", 35_472]])("looks at two other ports, and one variable says which: %s", async (said, first) => {
        expect({ ...await built(true, said) }).toEqual({ API: `http://127.0.0.1:${first}`, SOCKET: `ws://127.0.0.1:${first + 1}`, NATIVE_HOST: "com.cortex.launcher.test" });
    });

    it("is what these tests run", async () => { expect({ ...where }).toEqual({ ...await built(true, process.env.CORTEX_TEST_PORT) }); });

    it.each([-1, 0, 1])("is never led to the Cortex that somebody is using: %i after its first port", async (away) => {
        await expect(built(true, String((REAL.HTTP_API_PORT ?? 0) + away))).rejects.toThrow("somebody is using");
    });

    it.each(["80", "65535", "8e3", "-19472", "a port"])("takes only a port that has another one after it: not %s", async (said) => {
        await expect(built(true, said)).rejects.toThrow("CORTEX_TEST_PORT");
    });
});
