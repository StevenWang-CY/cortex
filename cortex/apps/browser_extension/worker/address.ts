/** Reading web addresses. */
import { sha256Hex } from "@shared/wire/manifest";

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
 * The last two parts of the host of a page on the web. Two pages of one site have the
 * same. Under a few endings two sites have it as well.
 */
export function domainOf(address: string | undefined): string | null {
    return onTheWeb(address)?.hostname.split(".").slice(-2).join(".") ?? null;
}

/** The page an address leads to. What stands behind a # is only a place on it. */
export function pageOf(address: string | undefined): string | null {
    const url = parse(address);
    if (url) url.hash = "";
    return url?.href ?? null;
}

/** Enough to know a page again, without keeping its address. */
export async function digestOf(address: string | undefined): Promise<string> {
    const page = pageOf(address);
    return page === null ? "" : (await sha256Hex(page)).slice(0, 16);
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
