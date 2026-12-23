/** Reading web addresses. */

/** Null if this is no address at all. */
export function parse(address: string | undefined): URL | null {
    try {
        return new URL(address ?? "");
    } catch {
        return null;
    }
}

/** An address on the web, as opposed to one of the browser's own pages or a file. */
export function onTheWeb(address: string | undefined): URL | null {
    const url = parse(address);
    return url?.protocol === "https:" || url?.protocol === "http:" ? url : null;
}

/**
 * Whether both may belong to one site: the last two parts of their hosts are the
 * same. Under a few endings that takes two sites for one, and never one for two.
 */
export function mayBeSameSite(one: string | undefined, other: string | undefined): boolean {
    const [here, there] = [one, other].map((address) => onTheWeb(address)?.hostname.split(".").slice(-2).join("."));
    return here !== undefined && here === there;
}

/** One page has one name, however it was reached. */
export function nameOf(address: string): string {
    const url = onTheWeb(address);
    if (!url) return address;
    const host = url.hostname.replace(/^www\.|^m\./, "");
    if (host === "youtu.be") return `https://youtube.com/watch?v=${url.pathname.slice(1)}`;
    if (host === "youtube.com" && url.searchParams.has("v")) return `https://youtube.com/watch?v=${url.searchParams.get("v") ?? ""}`;
    return `https://${host}${url.pathname.replace(/\/$/, "")}${host.endsWith("bilibili.com") ? url.search : ""}`;
}
