/** The sites that wait while somebody wants to stay on something, by the names people know them by. */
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

/** Which of them an address belongs to, if any. A host counts with everything below it, but for work, and nothing beside it. */
export function siteOf(address: string | undefined): string | null {
    const labels = onTheWeb(address)?.hostname.split(".") ?? [];
    for (let from = 0; from < labels.length - 1; from += 1) {
        const name = BY_HOST.get(labels.slice(from).join("."));
        if (name) return labels.slice(0, from).some((label) => FOR_WORK.has(label)) ? null : name;
    }
    return null;
}
