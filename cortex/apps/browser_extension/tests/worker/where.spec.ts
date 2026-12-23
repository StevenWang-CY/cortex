import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
import * as where from "../../worker/where";

const python = (file: string) => readFileSync(new URL(`../../../../${file}`, import.meta.url), "utf8");

it("is never the Cortex somebody is using", () => {
    expect({ ...where }).toEqual({ API: "http://127.0.0.1:19472", SOCKET: "ws://127.0.0.1:19473", NATIVE_HOST: "com.cortex.launcher.test" });
});

it("is as far from the real one as from one port to another, so the numbers are Cortex's own", () => {
    const ports = Object.fromEntries([...python("libs/config/ports.py").matchAll(/^(\w+)(?:: int)? = (\d+)$/gm)].map(([, name = "", port]) => [name, Number(port) + 10_000]));
    expect([where.API, where.SOCKET].map((address) => Number(new URL(address).port))).toEqual([ports.HTTP_API_PORT, ports.WEBSOCKET_PORT]);
});

it("asks for the native host under the name the app installs it by", () => {
    expect(python("scripts/install_native_host.py")).toContain(`"${where.NATIVE_HOST.replace(/\.test$/, "")}"`);
});
