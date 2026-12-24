/**
 * What kind of page a tab shows, in the words of `cortex/libs/schemas/context.py`.
 * It is worked out here because only the site's name leaves the browser.
 */
import { onTheWeb } from "../address";

export type Kind =
    | "documentation" | "educational" | "reference" | "code_host" | "ai_assistant"
    | "video" | "social" | "entertainment" | "other";

/** The first line that fits counts. They are read against the host and the path together. */
const KINDS: readonly (readonly [Kind, RegExp])[] = [
    ["educational", /^(?:[\w-]+\.)*(?:stackoverflow|stackexchange)\.com\//],
    ["documentation", /\.pdf$|^arxiv\.org\/pdf\/|^openreview\.net\/pdf/],
    ["educational", /^(?:arxiv\.org\/abs\/|openreview\.net\/forum|dl\.acm\.org\/doi|ieeexplore\.ieee\.org\/|paperswithcode\.com\/paper)/],
    ["reference", /^(?:[\w-]+\.)*(?:wikipedia\.org|semanticscholar\.org|doi\.org|dblp\.org)\/|^scholar\.google\.com\//],
    ["documentation", /^(?:docs?|devdocs|developer|pkg)\.|^(?:[\w-]+\.)*(?:readthedocs\.io|react\.dev|vuejs\.org|angular\.io)\/|\/docs?\/|documentation/],
    ["reference", /^(?:www\.)?(?:google\.[a-z.]+|bing\.com)\/search|^(?:www\.)?duckduckgo\.com\//],
    ["code_host", /^(?:[\w-]+\.)*(?:github|gitlab)\.com\/|^(?:bitbucket|codeberg)\.org\//],
    ["educational", /^(?:[\w-]+\.)*(?:leetcode\.(?:com|cn)|hackerrank\.com|codeforces\.com|codewars\.com|exercism\.org|neetcode\.io|coursera\.org|edx\.org|khanacademy\.org|udemy\.com|udacity\.com|brilliant\.org)\//],
    ["ai_assistant", /^(?:(?:gemini|bard)\.google\.com|chatgpt\.com|chat\.openai\.com|claude\.ai|copilot\.microsoft\.com|(?:www\.)?(?:perplexity\.ai|phind\.com|poe\.com))\//],
    ["video", /^(?:[\w-]+\.)*(?:youtube\.com|youtu\.be|vimeo\.com)\//],
    ["social", /^(?:[\w-]+\.)*(?:slack|discord|twitter|reddit|facebook)\.com\/|^(?:teams\.microsoft|x)\.com\//],
    ["entertainment", /^(?:[\w-]+\.)*(?:instagram|tiktok|netflix|9gag|buzzfeed|tumblr)\.com\/|^(?:[\w-]+\.)*twitch\.tv\//],
];

const DRAWS_AWAY: ReadonlySet<Kind> = new Set(["video", "social", "entertainment"]);

/** `draws`: whether somebody has said that this site draws them away. They know better than any list. */
export function kindOf(address: string | undefined, draws: boolean | null = null): Kind {
    const url = onTheWeb(address);
    if (!url) return "other";
    if (draws) return "entertainment";
    const where = `${url.hostname}${url.pathname}`.toLowerCase();
    const kind = KINDS.find(([, fits]) => fits.test(where))?.[0] ?? "other";
    return draws === false && DRAWS_AWAY.has(kind) ? "other" : kind;
}
