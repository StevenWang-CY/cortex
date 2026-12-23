import { useEffect, useState } from "preact/hooks";

/** Cortex answers at once. After this time a press was lost, and can be made again. */
const LOST_MS = 5_000;

interface Pressed {
    readonly on: string | undefined;
    answered: boolean;
}

/**
 * Whoever has pressed something waits for the answer: a document in which it is
 * not `so` any more, as it was when they pressed. One that only says the same once
 * more is none. After the answer it may be `so` again, because somebody else has
 * pressed something, and nobody waits for that.
 */
export function usePressed(so: unknown): readonly [waiting: boolean, press: () => void] {
    const [pressed, setPressed] = useState<Pressed | null>(null);
    const now = JSON.stringify(so);
    if (pressed && pressed.on !== now) pressed.answered = true;
    useEffect(() => {
        if (!pressed) return undefined;
        const lost = setTimeout(() => setPressed(null), LOST_MS);
        return () => clearTimeout(lost);
    }, [pressed]);
    return [pressed !== null && !pressed.answered, () => setPressed({ on: now, answered: false })];
}
