import type { ComponentChildren } from "preact";
import { useLayoutEffect, useRef } from "preact/hooks";

/** The name of a place that has just gone from the page together with whoever had the keyboard there. */
let handedOn = "";

/**
 * A place where one thing is pressed. What stands in it changes with every press:
 * a button becomes a question, and its answers become a button again. Whoever is
 * here with the keyboard stays here, and nobody else is brought here.
 *
 * If the same thing is pressed somewhere else on the page from now on, both places have
 * one `name`, and the keyboard goes along.
 */
export function Place({ name = "", children }: { name?: string; children: ComponentChildren }) {
    const place = useRef<HTMLSpanElement>(null);
    /** Had the keyboard, and lost it because it could not be pressed any more. */
    const lost = useRef<Element | null>(null);
    // Asked before the change is made. Afterwards the button may be gone, and the keyboard with it.
    const one = whoHasIt(place.current, lost.current);
    useLayoutEffect(() => {
        lost.current = null;
        if (!one || !place.current) return;
        const next = place.current.contains(one) ? one : firstOf(place.current);
        if (next instanceof HTMLElement && !next.matches(":disabled")) {
            next.focus();
            return;
        }
        lost.current = one;
        // Until something comes up here, or they go on to something else.
        document.addEventListener("focusin", () => { lost.current = null; }, { once: true });
    });
    useLayoutEffect(() => {
        if (name && name === handedOn) firstOf(place.current)?.focus();
        return () => {
            if (!name || !whoHasIt(place.current, lost.current)) return;
            handedOn = name;
            // The other one comes with the very same change, or not at all.
            queueMicrotask(() => { handedOn = ""; });
        };
    }, []);
    return <span class="place" ref={place} onClickCapture={take}>{children}</span>;
}

function firstOf(place: Element | null): HTMLElement | null {
    return place?.querySelector<HTMLElement>("button:not(:disabled), input:not(:disabled)") ?? null;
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
