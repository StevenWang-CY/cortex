/** Where Cortex listens, unless somebody has given it another port. */
export const USUAL = "ws://127.0.0.1:9473";

/**
 * Whether Cortex can be there. It listens at one address of this Mac and at no other, and the
 * connection carries what is open in the editor, so it never leads anywhere else.
 */
export function isHere(address: string): boolean {
    let url: URL;
    try {
        url = new URL(address);
    } catch {
        return false;
    }
    if (url.protocol !== "ws:" || url.username || url.password) return false;
    return url.hostname === "127.0.0.1" || url.hostname === "localhost";
}
