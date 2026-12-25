/**
 * What the pointer shows of a line that it rests on: the whole of what is cut, and where a
 * link leads. Otherwise there is nothing to show, and those who listen would only hear the
 * same twice.
 */
export function tip(line: Element, address = ""): void {
    // A letter may hang out of its line by a few pixels, and what is not cut off may hang out as far as it likes.
    const cut = [line, ...line.children].filter((part) => getComputedStyle(part).overflowY === "hidden"
        && (part.scrollWidth > part.clientWidth + 1 || part.scrollHeight > part.clientHeight + 6));
    const words = [...cut.map(({ textContent }) => textContent), address].filter(Boolean).join("\n");
    if (words) line.setAttribute("title", words);
    else line.removeAttribute("title");
}
