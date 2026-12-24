/** How much room words take, before they are drawn. */
let ruler: CanvasRenderingContext2D | null | undefined;

const fontOf = (letters: "--label" | "--hour"): string => getComputedStyle(document.documentElement).getPropertyValue(letters);

/** How long words are in these letters. Where nothing can measure them, Chinese letters count twice. */
export function lengthOf(words: string, letters: "--label" | "--hour" = "--label"): number {
    ruler ??= document.createElement("canvas").getContext("2d");
    if (!ruler) return [...words].reduce((sum, letter) => sum + (letter > "\u2e7f" ? 14 : 7), 0);
    ruler.font = fontOf(letters);
    return ruler.measureText(words).width;
}

const NOBODY_WAITS_LONGER_MS = 1_000;

/**
 * The typeface has come, the Chinese letters beside it as well. Whatever is measured before that is some
 * pixels too wide, and moves with the next picture. So a page draws nothing until then: some three
 * milliseconds, and on a Mac that has much to do a few more.
 */
export async function typefaceIsThere(): Promise<void> {
    const { fonts } = document as Partial<Document>;
    if (!fonts) return;
    let late: ReturnType<typeof setTimeout> | undefined;
    await Promise.race([
        fonts.load(fontOf("--label"), "a字").catch(() => undefined),
        new Promise((resolve) => { late = setTimeout(resolve, NOBODY_WAITS_LONGER_MS); }),
    ]);
    clearTimeout(late);
}
