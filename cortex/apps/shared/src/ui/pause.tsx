import { useState } from "preact/hooks";
import type { PauseAct, Quieted } from "../generated/cortex_schemas";
import { Ask } from "./ask";

const FOR: readonly (readonly [text: string, act: PauseAct])[] = [
    ["15 min", { kind: "pause", minutes: 15 }],
    ["1 hour", { kind: "pause", minutes: 60 }],
    ["Today", { kind: "day" }],
    ["Until I say", { kind: "pause" }],
];

/** Pause and resume. "Quiet" is no pause: Cortex keeps to itself, but the day goes on. */
export function PauseControl({ quieted, main = false, open, onOpen, onPause }: {
    quieted: Quieted | null | undefined;
    main?: boolean;
    open: boolean;
    onOpen: (open: boolean) => void;
    onPause: (act: PauseAct) => void;
}) {
    // Pressed, but not yet so. The daemon answers with the next document.
    const [pressed, setPressed] = useState<Quieted | null | undefined | "nothing">("nothing");
    const waiting = pressed === quieted;
    const say = (act: PauseAct) => {
        setPressed(quieted);
        onPause(act);
    };
    if (quieted && quieted.kind !== "quiet") {
        return (
            <button type="button" class={main ? "press main" : "press"} disabled={waiting} onClick={() => say({ kind: "resume" })}>
                Resume
            </button>
        );
    }
    return (
        <Ask
            label={waiting ? "Pausing…" : "Pause"} question="Pause for how long" answers={FOR} never="Keep going"
            main={main} disabled={waiting} open={open} onOpen={onOpen} onAnswer={say}
        />
    );
}
