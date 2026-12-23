/** So long two presses are one: the second was made before anybody could read what the first had brought. */
export const JUST_NOW_MS = 400;

/**
 * The second half of a double click presses nothing. The first half has done its
 * work, and by now another button may stand there, the answer to a question that
 * nobody has read yet. Said once for each page, in front of everything on it.
 */
export function pressOnce(page: Document): void {
    page.addEventListener("click", (event) => {
        if (event.detail < 2 || !(event.target instanceof Element) || !event.target.closest("a, button")) return;
        event.preventDefault();
        event.stopImmediatePropagation();
    }, { capture: true });
}
