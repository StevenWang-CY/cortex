/** How much room words take, before they are drawn. */
let ruler: CanvasRenderingContext2D | null | undefined;

/** How long words are in these letters. Where nothing can measure them, Chinese letters count twice. */
export function lengthOf(words: string, letters: "--label" | "--hour" = "--label"): number {
    ruler ??= document.createElement("canvas").getContext("2d");
    if (!ruler) return [...words].reduce((sum, letter) => sum + (letter > "\u2e7f" ? 14 : 7), 0);
    ruler.font = getComputedStyle(document.documentElement).getPropertyValue(letters);
    return ruler.measureText(words).width;
}
