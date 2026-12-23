/** What is said while Cortex cannot say anything itself: it is not there, or does not know us. */
import { isPaused } from "@shared/wire/front";
import type { DayView, Link, Snapshot } from "./snapshot";

/** "set up": the page that knows how, and goes on by itself once Cortex is there. */
export type Help = "start" | "stop" | "open" | "set up";

export interface Standing {
    readonly title: string;
    readonly text: string;
    /** What can be done about it from here, and how it is called. */
    readonly button: { readonly does: Help; readonly label: string } | null;
}

const APART: Readonly<Record<Exclude<Link, "up" | "unknown">, Standing>> = {
    starting: { title: "Starting Cortex.", text: "This takes a few seconds.", button: null },
    stopping: { title: "Stopping Cortex.", text: "It puts things away first.", button: null },
    down: {
        title: "Cortex isn’t running on this Mac.",
        text: "Your day so far is safe. Start it to carry on.",
        button: { does: "start", label: "Start Cortex" },
    },
    unlinked: {
        title: "Cortex doesn’t know this browser yet.",
        text: "Open Cortex, then Settings, Browser and editor, and connect it there.",
        button: { does: "set up", label: "Set it up" },
    },
    refused: {
        title: "Cortex didn’t let this browser in.",
        text: "Connect it again: in Cortex, under Settings, Browser and editor.",
        button: { does: "open", label: "Open Cortex" },
    },
    outdated: {
        title: "Cortex and this extension don’t fit together.",
        text: "One of them is older. Quit this browser and open it again. If that doesn’t help, get the latest Cortex.",
        button: { does: "set up", label: "Get the latest" },
    },
};

/** What somebody asked for and did not get, and where Cortex stands if that is still so. */
const TROUBLE: Readonly<Record<NonNullable<Snapshot["trouble"]>, Standing & { readonly while: Link }>> = {
    start: {
        while: "down",
        title: "Cortex didn’t start.",
        text: "Look for it in your Applications folder, or try once more from here.",
        button: { does: "start", label: "Try again" },
    },
    stop: {
        while: "down",
        title: "Cortex may still be running.",
        text: "Nobody confirmed that it stopped. Look at the menu bar, or try once more from here.",
        button: { does: "stop", label: "Try again" },
    },
    open: {
        while: "refused",
        title: "Cortex didn’t come forward.",
        text: "Press its mark in the menu bar. Then connect this browser again, under Settings, Browser and editor.",
        button: { does: "open", label: "Try again" },
    },
};

/**
 * Nothing is measured: Cortex is paused, the day was ended, or nobody is there. The
 * mark parts into two bars then, wherever it stands.
 */
export function isStill(ui: Pick<Snapshot, "link" | "trouble">, day: DayView | null): boolean {
    return standing(ui) !== null || (ui.link === "up" && day !== null && isPaused(day));
}

/** Null while Cortex speaks for itself, and before anybody knows. */
export function standing({ link, trouble }: Pick<Snapshot, "link" | "trouble">): Standing | null {
    if (link === "up" || link === "unknown") return null;
    // Whatever else is known about it says more than what did not work before.
    return trouble && TROUBLE[trouble].while === link ? TROUBLE[trouble] : APART[link];
}
