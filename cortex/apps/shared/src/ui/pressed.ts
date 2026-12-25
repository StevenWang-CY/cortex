import { useEffect, useState } from "preact/hooks";

/** Cortex answers at once. After this time a press was lost, and can be made again. The desktop waits as long. */
export const LOST_MS = 5_000;

/** What came of telling Cortex: false if it is known at once that nobody has heard it. */
export type Told = Promise<boolean> | undefined;

interface Pressed {
    readonly on: string | undefined;
    readonly lost: boolean;
    answered: boolean;
}

/** From a press to its answer. */
export interface Waiting {
    readonly waiting: boolean;
    /** Nobody has answered. That is so until something is pressed again, or has changed after all. */
    readonly lost: boolean;
    readonly press: (told: Told) => void;
    /** They have gone on to something else, and no longer care what has become of it. */
    readonly leave: () => void;
}

/**
 * Whoever has pressed something waits for the answer: a document in which it is
 * not `so` any more, as it was when they pressed. One that only says the same once
 * more is none. After the answer it may be `so` again, because somebody else has
 * pressed something, and nobody waits for that.
 */
export function usePressed(so: unknown): Waiting {
    const [pressed, setPressed] = useState<Pressed | null>(null);
    const now = JSON.stringify(so);
    if (pressed && pressed.on !== now) pressed.answered = true;
    useEffect(() => {
        if (!pressed || pressed.lost) return undefined;
        const late = setTimeout(() => { if (!pressed.answered) setPressed({ ...pressed, lost: true }); }, LOST_MS);
        return () => clearTimeout(late);
    }, [pressed]);
    const open = pressed !== null && !pressed.answered;
    return {
        waiting: open && !pressed.lost,
        lost: open && pressed.lost,
        press: (told) => {
            const mine: Pressed = { on: now, lost: false, answered: false };
            setPressed(mine);
            void told?.then((heard) => { if (!heard) setPressed((latest) => (latest === mine ? { ...mine, lost: true } : latest)); });
        },
        leave: () => setPressed(null),
    };
}
