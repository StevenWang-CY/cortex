/**
 * The sites that wait while somebody wants to stay on something: some that everybody knows, by the
 * names people have for them, and those somebody has named themselves, by their hosts.
 */
import { onTheWeb } from "../address";

const SITES: Readonly<Record<string, readonly string[]>> = {
    "9GAG": ["9gag.com"],
    "BuzzFeed": ["buzzfeed.com"],
    "Facebook": ["facebook.com"],
    "Instagram": ["instagram.com"],
    "Netflix": ["netflix.com"],
    "Reddit": ["reddit.com"],
    "TikTok": ["tiktok.com"],
    "Tumblr": ["tumblr.com"],
    "Twitch": ["twitch.tv"],
    "X": ["x.com", "twitter.com"],
    "YouTube": ["youtube.com", "youtu.be"],
};

export const NAMES: readonly string[] = Object.keys(SITES);

const BY_HOST = new Map(Object.entries(SITES).flatMap(([name, hosts]) => hosts.map((host) => [host, name] as const)));

/** Parts of such a site that people need at work, or that nobody looks at: developers.facebook.com, music.youtube.com. */
const FOR_WORK: ReadonlySet<string> = new Set(["api", "business", "dev", "developer", "developers", "docs", "music"]);

/** Endings that many share, before that of a country: bbc.co.uk is a site, and co.uk is none. */
const SHARED: ReadonlySet<string> = new Set(["ac", "co", "com", "edu", "gov", "net", "org"]);

/** Which of them an address belongs to, if any. A host counts with everything below it, but for work, and nothing beside it. */
export function siteOf(address: string | undefined, own: readonly string[] = []): string | null {
    const labels = onTheWeb(address)?.hostname.split(".") ?? [];
    for (let from = 0; from < labels.length - 1; from += 1) {
        const host = labels.slice(from).join(".");
        const name = own.includes(host) ? host : BY_HOST.get(host);
        if (name) return labels.slice(0, from).some((label) => FOR_WORK.has(label)) ? null : name;
    }
    return null;
}

/** The site somebody means who has typed this, or pasted the address of a page on it. Null if it is none. */
export function meant(typed: string): string | null {
    const text = typed.trim();
    const host = onTheWeb(text.includes("://") ? text : `https://${text}`)?.hostname.replace(/^(www|m)\./, "") ?? "";
    const labels = host.split("."), [first = ""] = labels, ending = labels.at(-1) ?? "";
    // A name without a dot is a computer nearby, and so is one that ends with a number.
    if (labels.length < 2 || labels.includes("") || !/[a-z]/.test(ending)) return null;
    if (labels.length === 2 && ending.length === 2 && SHARED.has(first)) return null;
    return siteOf(`https://${host}`) ?? host;
}
