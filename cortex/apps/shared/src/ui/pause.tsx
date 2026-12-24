import { useEffect, useRef } from "preact/hooks";
import type { PauseAct, Quieted } from "../generated/cortex_schemas";
import { isPaused } from "../wire/front";
import { Ask } from "./ask";
import { NO_ANSWER } from "./card";
import { Place } from "./place";
import { type Told, usePressed } from "./pressed";
import { say } from "./said";
import { Trouble } from "./trouble";

const FOR: readonly (readonly [text: string, act: PauseAct])[] = [
    ["15 min", { kind: "pause", minutes: 15 }],
    ["1 hour", { kind: "pause", minutes: 60 }],
    ["Today", { kind: "day" }],
    ["Until I say", { kind: "pause" }],
];

interface Props {
    quieted: Quieted | null | undefined;
    onPause: (act: PauseAct) => Told;
}

/** Whoever listens hears it when it changes, and not what stood there from the beginning. */
function useHeard(words: string): void {
    const heard = useRef(words);
    useEffect(() => {
        if (words !== heard.current && words) say(words);
        heard.current = words;
    }, [words]);
}

/**
 * Cortex keeps to itself until then, and the day goes on. Whoever has asked for that can end it.
 * The quiet hours of a week end by themselves.
 */
export function QuietLine({ quieted, onPause }: Props) {
    const { waiting, lost, press } = usePressed(quieted), quiet = quieted?.kind === "quiet" ? quieted : null;
    const words = !quiet ? "" : lost ? `${NO_ANSWER} It is still quiet.` : `${quiet.title}.`;
    useHeard(words);
    return quiet && (
        <p class="bar quiet">
            <span>{words}</span>
            {quiet.by_hand && (
                <button type="button" class="press" disabled={waiting} onClick={() => press(onPause({ kind: "resume" }))}>Speak again</button>
            )}
        </p>
    );
}

/** What is still so if nobody has answered. */
const STILL: Readonly<Partial<Record<PauseAct["kind"], string>>> = { pause: "It is not paused.", day: "The day goes on.", resume: "It has not resumed." };

/**
 * Pause and resume. In a pause "Resume" waits to be pressed, so there it is the `main`
 * button, if nothing else on the page is. Once the day is over nothing waits.
 */
export function PauseControl({ quieted, main = false, open, onOpen, onPause }: Props & {
    main?: boolean;
    open: boolean;
    onOpen: (open: boolean) => void;
}) {
    const { waiting, lost, press, leave } = usePressed(quieted), wanted = useRef<PauseAct["kind"]>("pause");
    const held = isPaused({ quieted });
    useHeard(held ? `${quieted?.title}.` : "");
    const want = (act: PauseAct) => {
        wanted.current = act.kind;
        press(onPause(act));
    };
    return (
        <>
            <Place name="pause">
                {held ? (
                    <button type="button" class={main && quieted?.kind === "pause" ? "press main" : "press"} disabled={waiting} onClick={() => want({ kind: "resume" })}>
                        Resume
                    </button>
                ) : (
                    <Ask
                        label={waiting ? "Pausing…" : "Pause"} question="Pause for how long" answers={FOR}
                        disabled={waiting} open={open} onAnswer={want}
                        onOpen={(now) => {
                            leave();
                            onOpen(now);
                        }}
                    />
                )}
            </Place>
            <Trouble words={lost ? `${NO_ANSWER} ${STILL[wanted.current] ?? ""}` : ""} />
        </>
    );
}
