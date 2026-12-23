/** Where Cortex listens unless somebody moved it. */
export const USUAL = "ws://127.0.0.1:9473";

/**
 * Whether an address is on this Mac. The connection carries the key to Cortex
 * and what is open in the editor, so it never leads anywhere else.
 */
export function isHere(address: string): boolean {
    let url: URL;
    try {
        url = new URL(address);
    } catch {
        return false;
    }
    if (url.protocol !== "ws:" || url.username || url.password) return false;
    return url.hostname === "localhost" || url.hostname === "[::1]" || /^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(url.hostname);
}
