import { spawnSync } from "node:child_process";
import { mkdtempSync, readdirSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { thisProcess } from "../src/participant/process";
import { journalOf } from "../src/participant/window";
import { contextOf, Memento } from "./editor/extension";
import { newWorld } from "./editor/vscode";

/** A process that has ended. */
const ENDED = spawnSync(process.execPath, ["-e", ""]).pid;

let folder: string;
let errors: string[];
beforeEach(() => {
    folder = mkdtempSync(path.join(tmpdir(), "cortex-window-"));
    errors = [];
});
afterEach(() => rmSync(folder, { recursive: true, force: true }));

const start = (own = new Memento(), session = newWorld().session) =>
    journalOf(contextOf(folder, own), session, { error: (text: string) => errors.push(text) } as never);
/** The extensions of the window stop. */
async function stops(name: string): Promise<void> {
    const journals = path.join(folder, "storage", "journals");
    const [file = ""] = readdirSync(journals).filter((one) => one.startsWith(name));
    renameSync(path.join(journals, file), path.join(journals, file.replace(await thisProcess(), (await thisProcess()).replace(/^\d+/, String(ENDED)))));
}

describe("a window", () => {
    it("is the same one after it was reloaded", async () => {
        const own = new Memento();
        const { name } = await start(own);
        await stops(name);
        expect((await start(own)).name).toBe(name);
    });

    it("is never mistaken for another one that is open", async () => {
        const [one, other] = await Promise.all([start(), start()]);
        expect(one.name).not.toBe(other.name);
    });

    it("is the same one after somebody has added a folder to it, though VS Code remembers nothing then", async () => {
        const { session } = newWorld();
        const { name } = await start(new Memento(), session);
        await stops(name);
        const own = new Memento();
        expect((await start(own, session)).name).toBe(name);
        // From now on it is remembered again, also after a reload.
        await stops(name);
        expect((await start(own)).name).toBe(name);
    });

    it("is not mistaken for another one where VS Code calls all of them the same", async () => {
        const { name } = await start(new Memento(), "someValue.sessionId");
        await stops(name);
        expect((await start(new Memento(), "someValue.sessionId")).name).not.toBe(name);
    });

    it("has a name also where nothing can be written, and nothing that lasts", async () => {
        writeFileSync(path.join(folder, "storage"), "in the way");
        const own = new Memento();
        const { lasts, name } = await start(own);
        expect([lasts, name]).toEqual([false, expect.stringMatching(/^vscode_[0-9a-f-]{36}$/)]);
        expect(errors).toHaveLength(1);
        expect(own.keys()).toEqual([]);
    });
});
