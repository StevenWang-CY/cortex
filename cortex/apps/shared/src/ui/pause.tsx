import type { PauseAct, Quieted } from "../generated/cortex_schemas";
import { Ask } from "./ask";
import { Place } from "./place";
import { usePressed } from "./pressed";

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
    const [waiting, press] = usePressed(quieted);
    const say = (act: PauseAct) => {
        press();
        onPause(act);
    };
    return (
        <Place>
            {quieted && quieted.kind !== "quiet" ? (
                <button type="button" class={main ? "press main" : "press"} disabled={waiting} onClick={() => say({ kind: "resume" })}>
                    Resume
                </button>
            ) : (
                <Ask
                    label={waiting ? "Pausing…" : "Pause"} question="Pause for how long" answers={FOR} never="Keep going"
                    main={main} disabled={waiting} open={open} onOpen={onOpen} onAnswer={say}
                />
            )}
        </Place>
    );
}
