/**
 * What is pressed counts once, and only if whoever pressed it can have seen it.
 *
 * What stands on a page of Cortex may be another thing in the next moment: a press opens
 * a question, a document from Cortex takes the place of the last one, a line goes and all
 * below it moves up. A press that was on its way by then was meant for something else. So
 * for a moment nothing can be pressed that has only just come, says something else than
 * before, or has moved under the pointer. The second half of a double click and a key that
 * is held down press nothing either.
 */

/** So long two presses are one, and so long nobody can have read what has just come. The desktop has the same. */
export const JUST_NOW_MS = 400;

const LONG_AGO = Number.NEGATIVE_INFINITY;
const PRESSABLE = "a, button";

interface Box { readonly left: number; readonly top: number; readonly right: number; readonly bottom: number }

/** How one thing that can be pressed looked when something had changed on the page. */
interface Seen {
    /** What it says and where it leads, and since when. */
    readonly words: string;
    readonly said: number;
    /** Where it is on the page, and since when. */
    readonly box: Box;
    readonly stood: number;
    /** Where it was before that, long enough to have been seen there. */
    readonly before: Box | null;
}

/** Said once for each page, at its beginning. */
export function pressOnce(page: Document): void {
    const seen = new WeakMap<Element, Seen>();
    /** The last press with the pointer, whether or not it counted, and the last one with a key. */
    let pointer: { readonly on: Element | null; readonly at: number } = { on: null, at: LONG_AGO };
    let key = LONG_AGO;

    const look = (): void => {
        const now = performance.now();
        for (const one of page.querySelectorAll(PRESSABLE)) seen.set(one, sight(one, seen.get(one), now));
    };
    /** Whether this can have been seen by somebody who presses it at this moment, at this place. A key has none. */
    const isReady = (one: Element, at: number, place: readonly [x: number, y: number] | null): boolean => {
        const about = seen.get(one);
        if (!about || at - about.said < JUST_NOW_MS) return false;
        return place === null || at - about.stood >= JUST_NOW_MS || isIn(about.before, place);
    };
    const click = (event: MouseEvent): void => {
        const one = event.target instanceof Element ? event.target.closest(PRESSABLE) : null;
        if (!one) return;
        const byPointer = event.detail > 0;
        // Return in a field presses the button of its form as well. That is meant for what was written, however new the button is.
        if (!byPointer && page.activeElement?.matches("input")) return;
        const twice = byPointer && pointer.on === one && event.timeStamp - pointer.at < JUST_NOW_MS;
        if (byPointer) pointer = { on: one, at: event.timeStamp };
        if (twice || !isReady(one, event.timeStamp, byPointer ? [event.pageX, event.pageY] : null)) drop(event);
    };
    const press = (event: KeyboardEvent): void => {
        if (event.key !== "Enter" && event.key !== " ") {
            // Whoever has touched another key in between has meant the next one.
            key = LONG_AGO;
            return;
        }
        const again = event.timeStamp - key < JUST_NOW_MS, held = event.repeat && event.key === "Enter";
        if (!event.repeat) key = event.timeStamp;
        // Whoever writes may hit Return as often as they like. What it brings up is no field any more.
        if ((again || held) && event.target instanceof Element && event.target.closest(PRESSABLE)) drop(event);
    };

    page.addEventListener("click", click, { capture: true });
    // With the middle button a link opens as well.
    page.addEventListener("auxclick", click, { capture: true });
    page.addEventListener("keydown", press, { capture: true });
    page.defaultView?.addEventListener("resize", look);
    new MutationObserver(look).observe(page.documentElement, { subtree: true, childList: true, characterData: true, attributes: true });
    look();
}

function drop(event: Event): void {
    event.preventDefault();
    event.stopImmediatePropagation();
}

function sight(one: Element, last: Seen | undefined, now: number): Seen {
    const words = [one.textContent, one.getAttribute("aria-label"), one.getAttribute("href")].join("\n"), box = boxOf(one);
    if (last?.words !== words) return { words, said: now, box, stood: now, before: null };
    if (isSame(last.box, box)) return last;
    return { ...last, box, stood: now, before: now - last.stood >= JUST_NOW_MS ? last.box : last.before };
}

/** On the page, and not in the window: whoever scrolls takes what they see along. */
function boxOf(one: Element): Box {
    const { left, top, right, bottom } = one.getBoundingClientRect();
    return { left: left + scrollX, top: top + scrollY, right: right + scrollX, bottom: bottom + scrollY };
}

function isSame(one: Box, other: Box): boolean {
    return (["left", "top", "right", "bottom"] as const).every((side) => Math.abs(one[side] - other[side]) < 1);
}

function isIn(box: Box | null, [x, y]: readonly [x: number, y: number]): boolean {
    return box !== null && x >= box.left && x <= box.right && y >= box.top && y <= box.bottom;
}
