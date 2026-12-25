/** Finding a file without ever leaving the folder it is supposed to be in. */
import { promises as fs } from "node:fs";
import path from "node:path";

/** Why there is no such file. */
export interface Problem {
    readonly code: string;
    /** A sentence for the person. */
    readonly detail: string;
}

/** The way from a folder to something in it, or null if it leads out. Nothing is looked up. */
export function wayTo(folder: string, file: string): string | null {
    const way = path.relative(folder, file);
    return way === "" || way === ".." || way.startsWith(`..${path.sep}`) || path.isAbsolute(way) ? null : way;
}

/** Where a file is below a folder, or null if it is not. Links are followed first, so none can lead out. */
export async function below(folder: string, file: string): Promise<string | null> {
    return wayTo(await fs.realpath(folder), await fs.realpath(file));
}

/**
 * The path of an existing file below this folder, spelled as it is on the disk.
 * A link keeps the name it was asked for by: that is what the window calls it.
 */
export async function within(folder: string, file: string): Promise<string | Problem> {
    const name = path.basename(file);
    try {
        const way = await below(folder, file);
        if (way === null) return { code: "outside", detail: `${name} lies outside the folder that is open in VS Code` };
        const real = path.join(folder, way), asked = path.normalize(file);
        if ((await fs.stat(file)).isFile()) return real.toLowerCase() === asked.toLowerCase() ? real : asked;
    } catch {
        // It is not there.
    }
    return { code: "not_there", detail: `VS Code could not find ${name}` };
}
