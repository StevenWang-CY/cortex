import type { Standing } from "./snapshot";

/**
 * What is said while Cortex itself cannot be heard. Everything else that a
 * person reads in this window comes from Cortex, in its own words.
 */
export interface Apart {
    /** In the status bar. */
    readonly short: string;
    readonly title: string;
    readonly text: string;
    /** What helps, as the label of a button. */
    readonly button: string | null;
}

const STARTING: Apart = { short: "Starting Cortex", title: "Starting Cortex.", text: "This takes a few seconds.", button: null };

export const APART: Readonly<Record<Exclude<Standing, "looking">, Apart>> = {
    starting: STARTING,
    // It is there, and has not said anything yet.
    up: STARTING,
    down: {
        short: "Cortex isn’t running",
        title: "Cortex isn’t running on this Mac.",
        text: "Your day so far is safe. Start it to carry on.",
        button: "Start Cortex",
    },
    missing: {
        short: "Cortex isn’t on this Mac",
        title: "Cortex isn’t on this Mac.",
        text: "It is an app of its own, and this panel shows what it has to say.",
        button: "Get the app",
    },
    refused: {
        short: "Cortex isn’t connected",
        title: "Cortex didn’t let this editor in.",
        text: "Quit Cortex and open it again. It then leaves a new key for the editor.",
        button: "Open Cortex",
    },
    outdated: {
        short: "Cortex isn’t connected",
        title: "Cortex and this extension don’t fit together.",
        text: "One of them is older. In Cortex, open Settings, Browser and editor, and connect this editor again.",
        button: "Open Cortex",
    },
};
