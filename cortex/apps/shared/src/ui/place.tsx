import type { ComponentChildren } from "preact";
import { useLayoutEffect, useRef } from "preact/hooks";
import { JUST_NOW_MS } from "./once";

/**
 * A place where one thing is pressed. What stands in it changes with every press:
 * a button becomes a question, and its answers become a button again. Whoever is
 * here with the keyboard stays here, and nobody else is brought here.
 */
export function Place({ children }: { children: ComponentChildren }) {
    const place = useRef<HTMLSpanElement>(null);
    /** Had the keyboard, and lost it because it could not be pressed any more. */
    const lost = useRef<Element | null>(null);
    // Asked before the change is made. Afterwards the button may be gone, and the keyboard with it.
    const one = whoHasIt(place.current, lost.current);
    useLayoutEffect(() => {
        lost.current = null;
        if (!one || !place.current) return;
        const next = place.current.contains(one) ? one : place.current.querySelector("button:not(:disabled), input:not(:disabled)");
        if (next instanceof HTMLElement && !next.matches(":disabled")) {
            next.focus();
            return;
        }
        lost.current = one;
        // Until something comes up here, or they go on to something else.
        document.addEventListener("focusin", () => { lost.current = null; }, { once: true });
    });
    const pressed = useRef(-JUST_NOW_MS);
    /**
     * A key that is held down, or hit twice, presses again, and by then something else
     * may stand here. Whoever has touched another key in between has meant it.
     */
    const onceByKey = (event: KeyboardEvent) => {
        if (event.key !== "Enter" && event.key !== " ") {
            pressed.current = -JUST_NOW_MS;
            return;
        }
        if (!(event.target instanceof HTMLButtonElement)) return;
        const again = event.timeStamp - pressed.current < JUST_NOW_MS;
        if (again || (event.repeat && event.key === "Enter")) event.preventDefault();
        if (!event.repeat) pressed.current = event.timeStamp;
    };
    return <span class="place" ref={place} onClickCapture={take} onKeyDownCapture={onceByKey}>{children}</span>;
}

function whoHasIt(place: Element | null, lost: Element | null): Element | null {
    // Beside this page there may be another one, where somebody is writing at this moment.
    if (!document.hasFocus()) return null;
    const { activeElement: at } = document;
    if (at === null || at === document.body) return lost;
    return place?.contains(at) ? at : null;
}

/** Not every browser gives the keyboard to a button that is pressed with the mouse. */
function take({ target }: Event): void {
    if (target instanceof Element) target.closest("button")?.focus();
}
