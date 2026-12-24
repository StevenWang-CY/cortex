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

/** What is still so if nobody has answered. */
const STILL: Readonly<Partial<Record<PauseAct["kind"], string>>> = { pause: "It is not paused.", day: "The day goes on.", resume: "It has not resumed." };

/** Pause and resume. "Quiet" is no pause: Cortex keeps to itself, but the day goes on. */
export function PauseControl({ quieted, main = false, open, onOpen, onPause }: {
    quieted: Quieted | null | undefined;
    main?: boolean;
    open: boolean;
    onOpen: (open: boolean) => void;
    onPause: (act: PauseAct) => Told;
}) {
    const { waiting, lost, press, leave } = usePressed(quieted), wanted = useRef<PauseAct["kind"]>("pause");
    const held = isPaused({ quieted }), title = held ? quieted?.title ?? "" : "", heard = useRef(title);
    useEffect(() => {
        if (title !== heard.current && title) say(`${title}.`);
        heard.current = title;
    }, [title]);
    const want = (act: PauseAct) => {
        wanted.current = act.kind;
        press(onPause(act));
    };
    return (
        <>
            <Place>
                {held ? (
                    <button type="button" class={main ? "press main" : "press"} disabled={waiting} onClick={() => want({ kind: "resume" })}>
                        Resume
                    </button>
                ) : (
                    <Ask
                        label={waiting ? "Pausing…" : "Pause"} question="Pause for how long" answers={FOR} never="Keep going"
                        main={main} disabled={waiting} open={open} onAnswer={want}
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
