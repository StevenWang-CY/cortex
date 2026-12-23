/** The learning sites, and how one sees on each of them how far somebody is. */
import type { Place, Reading } from "../between/messages";

export interface Site {
    readonly name: string;
    readonly what: Reading["what"];
    readonly hosts: readonly string[];
    /** Only these pages of it. */
    readonly pages?: RegExp;
    /** What the site adds to every title. */
    readonly tail?: RegExp;
    readonly place: () => Place | null;
}

/** Shorter than this it is a clip, and a live stream has no end at all. */
const SHORTEST_VIDEO_S = 60;

const either = (...places: readonly (() => Place | null)[]) => () => {
    for (const place of places) {
        const found = place();
        if (found) return found;
    }
    return null;
};
const open = (): Place => ({ kind: "open" });

export const SITES: readonly Site[] = [
    { name: "youtube", what: "video", hosts: ["youtube.com"], pages: /^\/watch/, tail: / - YouTube$/, place: video },
    { name: "bilibili", what: "video", hosts: ["bilibili.com"], pages: /^\/video\//, tail: /_哔哩哔哩.*$/, place: video },
    { name: "coursera", what: "course_lecture", hosts: ["coursera.org"], pages: /^\/learn\//, tail: / \| Coursera$/, place: either(video, scroll) },
    { name: "edx", what: "course_lecture", hosts: ["edx.org"], tail: / \| edX$/, place: either(video, scroll) },
    { name: "khan academy", what: "course_lecture", hosts: ["khanacademy.org"], tail: / \| Khan Academy$/, place: either(video, scroll) },
    { name: "udemy", what: "course_lecture", hosts: ["udemy.com"], pages: /^\/course\//, tail: / \| Udemy$/, place: video },
    { name: "udacity", what: "course_lecture", hosts: ["udacity.com"], place: either(video, scroll) },
    { name: "hackerrank", what: "code_problem", hosts: ["hackerrank.com"], pages: /\/challenges\//, tail: / \| HackerRank$/, place: open },
    { name: "codeforces", what: "code_problem", hosts: ["codeforces.com"], pages: /\/problem\//, tail: / - Codeforces$/, place: scroll },
    { name: "mdn", what: "article", hosts: ["developer.mozilla.org"], pages: /\/docs\//, tail: / \| MDN$/, place: scroll },
    { name: "read the docs", what: "article", hosts: ["readthedocs.io"], place: scroll },
    { name: "colab", what: "notebook", hosts: ["colab.research.google.com"], tail: /(?:\.ipynb)? - (?:Google )?Colab.*$/, place: cell },
    { name: "google slides", what: "slides", hosts: ["docs.google.com"], pages: /^\/presentation\//, tail: / - Google Slides$/, place: open },
];

export function siteAt({ hostname, pathname }: Pick<Location, "hostname" | "pathname">): Site | null {
    return SITES.find(({ hosts, pages }) =>
        hosts.some((host) => hostname === host || hostname.endsWith(`.${host}`)) && (pages?.test(pathname) ?? true)) ?? null;
}

// -- places --------------------------------------------------------------------------

function video(): Place | null {
    const all = [...document.querySelectorAll("video")].filter(({ duration }) => Number.isFinite(duration) && duration >= SHORTEST_VIDEO_S);
    // Beside the lecture there may be previews. They are small.
    const [main] = all.sort((one, other) => other.clientWidth * other.clientHeight - one.clientWidth * one.clientHeight);
    return main ? { kind: "video", at: main.currentTime, of: main.duration } : null;
}

/** A page that is hardly longer than the window has no place to come back to. */
function scroll(): Place | null {
    // Pages written in the old way call their whole length their height, so the window has to tell.
    const { scrollHeight } = document.documentElement;
    if (scrollHeight <= innerHeight * 1.2) return null;
    return { kind: "scroll", percent: Math.min(100, 100 * scrollY / (scrollHeight - innerHeight)) };
}

function cell(): Place | null {
    const cells = [...document.querySelectorAll("div.cell")];
    const at = cells.findIndex((one) => one.matches(".focused, :focus-within"));
    return at < 0 ? { kind: "open" } : { kind: "cell", at: at + 1, of: cells.length };
}
