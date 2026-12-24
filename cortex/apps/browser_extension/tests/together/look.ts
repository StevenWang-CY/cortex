/** What somebody can read on a page. It runs there, so it may use nothing from outside of itself. */
export interface Seen {
    /** From top to bottom, a line for each part. The hours of the drawing are left out. */
    readonly words: readonly string[];
    /** What can be pressed. */
    readonly buttons: readonly string[];
    /** The line of the day, as it is read out. Empty if there is none. */
    readonly line: string;
    /** The marker on the line stands in two parts, as in a pause, and so does the mark of the app. */
    readonly parted: { readonly marker: boolean; readonly mark: boolean };
}

export function look(): Seen {
    const plain = (text: string | null | undefined): string => (text ?? "").replace(/\s+/g, " ").trim();
    const isSeen = (one: Element): boolean => {
        const { width, height } = one.getBoundingClientRect(), { display, visibility, opacity } = getComputedStyle(one);
        // Such a one has no box of its own, but what is in it has.
        return display === "contents" || (width > 1 && height > 1 && visibility !== "hidden" && opacity !== "0");
    };
    const isOneThing = (one: Element): boolean =>
        one.matches("button, a, textarea, input") || (one.matches("p, h1, h2, li, label") && !one.querySelector("p, h1, h2, li, button, a, svg"));
    const textOf = (one: HTMLElement): string =>
        plain(one instanceof HTMLTextAreaElement || one instanceof HTMLInputElement ? one.value : one.innerText);
    const read = (part: Node): readonly string[] => {
        if (!(part instanceof HTMLElement)) return part instanceof Text ? [plain(part.data)] : [];
        if (!isSeen(part)) return [];
        return isOneThing(part) ? [textOf(part)] : [...part.childNodes].flatMap(read);
    };
    const page = document.getElementById("app") ?? document.body, day = page.querySelector("svg.day");
    return {
        words: [...page.childNodes].flatMap(read).filter((words) => words !== ""),
        buttons: [...page.querySelectorAll("button")].filter(isSeen).map((one) => `${textOf(one)}${one.disabled ? " (off)" : ""}`),
        line: day?.getAttribute("aria-label") ?? "",
        parted: { marker: day?.querySelector("path.held") != null, mark: page.querySelector('.brand path[d^="M7.5"]') != null },
    };
}
