/**
 * What is new on a page, for those who listen. One region on it is heard whenever its
 * words change. Such a region has to be there before: one that comes together with its
 * words is not read. And it is empty again after a while, because whoever goes through
 * the page later would come upon something there that was so once.
 */
let region: HTMLElement | null = null;
let emptied: ReturnType<typeof setTimeout> | undefined;
/** What stands on the page now, by what it is about. */
const standing = new Map<string, string>();

/** A voice that has something else to say comes to it late. */
const STAYS_MS = 10_000;

/** Said once for each page, at its beginning. */
export function listenHere(page: Document): void {
    region = page.createElement("p");
    region.className = "unseen";
    region.setAttribute("role", "status");
    page.body.append(region);
    standing.clear();
}

/** The same words once more are news again. Nothing at all is none. */
export function say(words: string): void {
    if (!region || !words) return;
    const here = region;
    here.textContent = here.textContent === words ? `${words}\u00a0` : words;
    clearTimeout(emptied);
    emptied = setTimeout(() => { here.textContent = ""; }, STAYS_MS);
}

/**
 * What stands there about one thing. It is heard when it changes, and not when it stood there
 * from the beginning. The page remembers it, because what shows it may move about on it.
 */
export function stands(about: string, words: string): void {
    const before = standing.get(about);
    standing.set(about, words);
    if (before !== undefined && before !== words) say(words);
}
