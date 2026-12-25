import { existsSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { setTimeout as sleep } from "node:timers/promises";

/** A folder for a browser to live in. */
export const newFolder = (name: string): string => mkdtempSync(path.join(tmpdir(), `cortex-${name}-`));

/**
 * Delete such a folder. When the browser is gone, one of its helpers may still be
 * writing there, and then the folder is not empty, or it is there again.
 */
export async function throwAway(folder: string): Promise<void> {
    for (let tries = 1; existsSync(folder); tries += 1) {
        if (tries > 50) throw new Error(`somebody goes on writing into ${folder}`);
        try {
            rmSync(folder, { recursive: true, force: true });
        } catch {
            // Something came in between. The next time it goes as well.
        }
        await sleep(100);
    }
}
