/**
 * Names for processes that stay true. A number alone does not: when the Mac is
 * started again, its numbers are given out from the beginning, and an old one
 * soon belongs to somebody else.
 */
import { execFile } from "node:child_process";

let asked: Promise<string> | null = null;

/** Which start of the Mac this is. */
function thisStart(): Promise<string> {
    asked ??= new Promise((resolve) => {
        execFile("/usr/sbin/sysctl", ["-n", "kern.bootsessionuuid"], (_error, uuid) => resolve(uuid.slice(0, 8) || "unknown"));
    });
    return asked;
}

export async function thisProcess(): Promise<string> {
    return `${process.pid}-${await thisStart()}`;
}

/** Whether the process of this name is still there. */
export async function isAlive(name: string): Promise<boolean> {
    const [number, start] = name.split("-");
    if (start !== await thisStart()) return false;
    try {
        process.kill(Number(number), 0);
        return true;
    } catch (error) {
        // Somebody else's process is alive as well.
        return error instanceof Error && "code" in error && error.code === "EPERM";
    }
}
