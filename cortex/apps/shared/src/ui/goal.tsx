/**
 * The first line. It is the goal, or asks for one, and this is where one writes it.
 *
 * Until Cortex has answered, the new goal stands here already. If no answer comes, the
 * line is open again with the words in it: what somebody has written is never lost.
 */
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";
import type { DayView } from "../generated/cortex_schemas";
import { NO_ANSWER } from "./card";
import { Phrases } from "./phrases";
import { Place } from "./place";
import { type Told, usePressed } from "./pressed";
import { tip } from "./tip";
import { Trouble } from "./trouble";

export const QUESTION = "What are you working on?";
/** Letters in a goal. Cortex takes no more. */
const LONGEST = 200;

/**
 * What stands under the first line: how it goes, or until when Cortex is quiet. If the first
 * line asks for a goal, what the document has for it stands here as well, unless that is the
 * same question. `brief`: something else takes the place of how it goes.
 */
export function underGoal({ title, asks: itAsks = false, detail, quieted }: DayView, asks: boolean, brief = false): string {
    const how = quieted?.kind === "quiet" ? `${quieted.title}.` : brief ? "" : detail;
    return [asks && !itAsks ? title : "", how].filter(Boolean).join(" ");
}

/** The goal, and what the person is doing about it. */
export interface Writing {
    /** What stands in the first line now. Empty if there is no goal. */
    readonly goal: string;
    /** Others there were before. */
    readonly others: readonly string[];
    readonly open: boolean;
    /** What the field begins with. */
    readonly words: string;
    /** What became of the last one, if nothing did. */
    readonly trouble: string;
    readonly onOpen: (open: boolean) => void;
    readonly onGoal: (title: string) => void;
}

/**
 * A page asks for this at its top, because the line may be gone from it for a while before
 * anybody has answered. `open` says whether the field is there: a page has one question at
 * a time. It opens by itself only for words that nobody has taken.
 */
export function useGoal(day: DayView, open: boolean, onOpen: (open: boolean) => void, tell: (title: string) => Told): Writing {
    const now = day.title_is_goal ? day.title : "";
    const { waiting, lost, press, leave } = usePressed(now), [sent, setSent] = useState("");
    const missing = lost && sent !== now;
    useEffect(() => { if (missing) onOpen(true); }, [missing]);
    return {
        goal: waiting ? sent : now,
        others: (day.recent_goals ?? []).filter((goal) => goal !== now).slice(0, 3),
        open,
        words: waiting || missing ? sent : now,
        trouble: missing ? `${NO_ANSWER} ${now ? "The goal is still the old one." : "The goal is not set."}` : "",
        onOpen: (open) => {
            if (missing) leave();
            onOpen(open);
        },
        onGoal: (title) => {
            onOpen(false);
            if (title === now && !waiting && !missing) return;
            setSent(title);
            press(tell(title));
        },
    };
}

/** `look` is the class of the first line on this page, and of the field that takes its place. */
export function Goal({ goal, others, open, words, trouble, onOpen, onGoal, look = "title" }: Writing & { look?: string }) {
    const field = useRef<HTMLInputElement>(null), before = useRef(goal);
    // The answer has come after all: what stands in the field is the goal by now.
    useEffect(() => {
        if (goal !== before.current && field.current?.value === goal) onOpen(false);
        before.current = goal;
    }, [goal]);
    // What is typed replaces the old goal, and goes on after words that nobody has taken yet. This has
    // to be so before the first letter comes, or the letters before it would be replaced as well.
    useLayoutEffect(() => { if (open) field.current?.setSelectionRange(trouble ? words.length : 0, words.length); }, [open]);
    if (!open) {
        return (
            <Place>
                <h1 class={look}>
                    <button
                        type="button" class={goal ? "goal" : "goal none"} aria-description={goal ? "Change the goal" : "Set a goal"}
                        onPointerEnter={({ currentTarget }) => tip(currentTarget)} onClick={() => onOpen(true)}
                    >
                        <Phrases text={goal || QUESTION} />
                    </button>
                </h1>
            </Place>
        );
    }
    return (
        <Place>
            <form
                class="writing"
                onSubmit={(event) => {
                    event.preventDefault();
                    onGoal(String(new FormData(event.currentTarget).get("goal") ?? "").replace(/\s+/g, " ").trim());
                }}
                onKeyDown={(event) => {
                    if (event.key !== "Escape") return;
                    event.preventDefault();
                    onOpen(false);
                }}
            >
                <h1 class="unseen">{QUESTION}</h1>
                <input
                    ref={field} class={look} name="goal" type="text" dir="auto" defaultValue={words} maxLength={LONGEST}
                    placeholder={QUESTION} aria-label={QUESTION} autocomplete="off" spellcheck={false}
                />
                <Trouble words={trouble} />
                {others.length > 0 && (
                    <ul class="rows" aria-label="Goals you had before">
                        {others.map((other) => (
                            <li key={other}>
                                <button type="button" class="line" onPointerEnter={({ currentTarget }) => tip(currentTarget)} onClick={() => onGoal(other)}>
                                    <strong>{other}</strong>
                                </button>
                            </li>
                        ))}
                    </ul>
                )}
                <div class="bar foot">
                    <button type="submit" class="press main">Set the goal</button>
                    {goal && <button type="button" class="press" onClick={() => onGoal("")}>No goal</button>}
                    <button type="button" class="press far" onClick={() => onOpen(false)}>Never mind</button>
                </div>
            </form>
        </Place>
    );
}
