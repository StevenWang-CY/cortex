/** What ends up in somebody's editor, built as it is for a release. */
import { execFileSync } from "node:child_process";
import { readFileSync, statSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { listFiles } from "@vscode/vsce";
import { beforeAll, describe, expect, it } from "vitest";
import manifest from "../package.json";
import { APART } from "../src/apart";
import { isHere, USUAL } from "../src/connection/address";
import { VIEW } from "../src/panel/panel";

const HERE = fileURLToPath(new URL("..", import.meta.url));
const at = (file: string): string => path.join(HERE, file);
/** What Cortex says itself is in the last one. The others are for what a person writes. */
const FONTS = ["voice-cyrillic.woff", "voice-greek.woff", "voice-latin.woff", "voice.woff2"];

beforeAll(() => { execFileSync(process.execPath, [at("build.mjs")]); });

describe("the package", () => {
    it("holds what runs, the page about it, the licences that come with it, and nothing else", async () => {
        expect((await listFiles({ cwd: HERE })).sort()).toEqual([
            "LICENSE", "README.md", "out/NOTICES.txt", "out/cortex.svg", "out/extension.js",
            "out/panel/OFL.txt", "out/panel/panel.css", "out/panel/panel.js", ...FONTS.map((file) => `out/panel/${file}`), "package.json",
        ]);
    });

    it("starts without any other package", () => {
        const start = `
            const Module = require("node:module"), load = Module._load, asked = [];
            // \`ws\` looks for these two, and does without them.
            const known = [process.argv[1], "bufferutil", "utf-8-validate"];
            Module._load = (name, ...rest) => {
                if (name === "vscode") return { DiagnosticSeverity: {} };
                if (!Module.isBuiltin(name) && !known.includes(name)) asked.push(name);
                return load(name, ...rest);
            };
            const { activate } = require(process.argv[1]);
            console.log(JSON.stringify([typeof activate, asked]));`;
        const answer: unknown = JSON.parse(execFileSync(process.execPath, ["-e", start, at("out/extension.js")], { encoding: "utf8" }));
        expect(answer).toEqual(["function", []]);
    });

    it("names the licence of everything that was built in", () => {
        const notices = readFileSync(at("out/NOTICES.txt"), "utf8");
        expect([...notices.matchAll(/^(\S+) \d+\.\d+\.\d+$/gm)].map(([, name]) => name)).toEqual(["preact", "ws"]);
    });

    it("has a small panel", () => {
        const sizes = (...files: string[]): number[] => files.map((file) => statSync(at(`out/panel/${file}`)).size);
        expect(sizes("panel.js", "panel.css").reduce((one, other) => one + other)).toBeLessThan(50_000);
        for (const size of sizes(...FONTS)) expect(size).toBeLessThan(25_000);
    });

    it("loads nothing from anywhere else", () => {
        const [style, script] = ["panel.css", "panel.js"].map((file) => readFileSync(at(`out/panel/${file}`), "utf8"));
        expect([...String(style).matchAll(/url\(([^)]+)\)/g)].map(([, address]) => address)).toEqual(expect.arrayContaining(FONTS.map((file) => `"./${file}"`)));
        expect([...String(style).matchAll(/url\(([^)]+)\)/g)]).toHaveLength(FONTS.length);
        // The names of these two are not addresses: that is what SVG and MathML are called.
        expect([...String(script).matchAll(/https?:\/\/[^"'`]+/g)].every(([address]) => address.startsWith("http://www.w3.org/"))).toBe(true);
    });
});

describe("the settings", () => {
    const settings = manifest.contributes.configuration.properties;

    it.each(Object.entries(settings))("%s is for the person to decide, not for a folder that was opened", (name, { scope }) => {
        expect(scope).toBe("machine");
        expect(manifest.capabilities.untrustedWorkspaces.supported).toBe("limited");
        expect(manifest.capabilities.untrustedWorkspaces.restrictedConfigurations).toContain(name);
    });

    it.each([
        USUAL, "ws://localhost:9473", "ws://[::1]:9473", "ws://127.0.0.2", "ws://127.0.0.1:9473/",
        "ws://10.0.0.5:9473", "ws://cortex.example.com:9473", "ws://127.0.0.1.evil.example:9473", "wss://127.0.0.1:9473", "http://127.0.0.1:9472", "ws://a:b@127.0.0.1", "",
    ])("warn about an address exactly if it will not be used: %j", (address) => {
        expect(new RegExp(settings["cortex.address"].pattern).test(address)).toBe(isHere(address));
    });

    it("start with the address Cortex usually has", () => expect(settings["cortex.address"].default).toBe(USUAL));
});

it("the view that is contributed is the one that is filled", () => {
    expect(manifest.contributes.views.cortex.map(({ id }) => id)).toEqual([VIEW]);
    expect(manifest.contributes.viewsContainers.activitybar.map(({ id }) => id)).toEqual(Object.keys(manifest.contributes.views));
});

it("the icon is a glyph in one colour, on nothing", () => {
    const icon = readFileSync(at(String(manifest.contributes.viewsContainers.activitybar[0]?.icon)), "utf8");
    expect(icon).toContain('viewBox="0 0 24 24"');
    // VS Code uses it as a mask, so whatever is filled becomes a block.
    expect([...icon.matchAll(/(?:fill|stroke)="([^"]+)"/g)].map(([, colour]) => colour)).toEqual(["none", "currentColor"]);
});

it("nothing a person can read here is an engineer's word", () => {
    const { contributes, capabilities, displayName, description } = manifest;
    const words = [
        displayName, description, capabilities.untrustedWorkspaces.description, JSON.stringify(Object.values(APART)),
        ...contributes.viewsContainers.activitybar.map(({ title }) => title), ...contributes.views.cortex.map(({ name }) => name),
        ...Object.values(contributes.configuration.properties).flatMap((one) => [one.description, "patternErrorMessage" in one ? one.patternErrorMessage : ""]),
    ].join("\n");
    expect(words).toContain("Cortex isn’t running on this Mac.");
    expect(words).not.toMatch(/daemon|intervention|socket|backend|bridge|handshake|offline|overwhelm|flow|\bLLM\b|\bstate\b/i);
});
