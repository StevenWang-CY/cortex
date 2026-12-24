/**
 * What is new on a page, for those who listen. One region on it is heard whenever its
 * words change. Such a region has to be there before: one that comes together with its
 * words is not read.
 */
let region: HTMLElement | null = null;

/** Said once for each page, at its beginning. */
export function listenHere(page: Document): void {
    region = page.createElement("p");
    region.className = "unseen";
    region.setAttribute("role", "status");
    page.body.append(region);
}

/** The same words once more are news again. Nothing at all is none. */
export function say(words: string): void {
    if (!region || !words) return;
    region.textContent = region.textContent === words ? `${words}\u00a0` : words;
}
