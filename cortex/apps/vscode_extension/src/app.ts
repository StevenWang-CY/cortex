import { execFile } from "node:child_process";

/** Where the app can be had. */
export const RELEASES = "https://github.com/StevenWang-CY/cortex/releases";

/** Where the app is once it is installed. Only if it is not there, macOS is asked where else: it may know several copies. */
const PLACES = [["/Applications/Cortex.app"], ["-b", "com.cortex.daemon"]];

/**
 * Start the app, or bring its window forward if it runs. False if it is not on
 * this Mac. macOS opens it, as if it had been clicked: a process that VS Code
 * started itself would have VS Code's permissions instead of its own.
 */
export async function openApp(): Promise<boolean> {
    for (const place of PLACES) if (await opens(place)) return true;
    return false;
}

function opens(place: readonly string[]): Promise<boolean> {
    return new Promise((resolve) => {
        execFile("/usr/bin/open", place, (error) => resolve(error === null));
    });
}
