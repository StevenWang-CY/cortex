import type { RefObject } from "preact";
import { useEffect, useReducer, useRef, useState } from "preact/hooks";
import type { StepView, SuggestionView } from "../generated/cortex_schemas";
import { type Act, type Card, mayPress, news, Standing } from "./card";
import { Phrases } from "./phrases";
import { Place } from "./place";
import { LOST_MS, type Told } from "./pressed";
import { say } from "./said";

export type { Act } from "./card";

/** A suggestion that is to be seen now, and how to press something on it. */
export interface Shown {
    readonly card: Card;
    readonly onAct: (act: Act) => void;
    readonly place: RefObject<HTMLElement | null>;
}

/**
 * The one suggestion to show at this moment, if there is one. It goes when its time is over,
 * but not from under somebody who is on it. `there`: Cortex can hear what is pressed, and
 * nobody looks on whom it does not concern.
 */
export function useSlip(latest: SuggestionView | null, there: boolean, tell: (act: Act, view: SuggestionView) => Told): Shown | null {
    const place = useRef<HTMLElement | null>(null), heard = useRef<Card | null>(null), kept = useRef<Standing | null>(null);
    const [, again] = useReducer((times: number) => times + 1, 0);
    const now = Date.now(), standing = kept.current = (there ? kept.current : null) ?? new Standing();
    if (there) standing.hear(latest, now);
    const card = standing.card(now, isHeld(place.current)), wait = card && standing.lookAgain(now);
    useEffect(() => {
        if (wait === null) return undefined;
        const later = setTimeout(again, wait, 0);
        return () => clearTimeout(later);
    });
    useEffect(() => {
        if (card) say(news(heard.current, card));
        heard.current = card;
    });
    const nobodyAnswers = () => {
        standing.nobodyAnswers();
        again(0);
    };
    useEffect(() => {
        if (!card?.waits) return undefined;
        const late = setTimeout(nobodyAnswers, LOST_MS);
        return () => clearTimeout(late);
    }, [standing, card?.view.rev, card?.waits]);
    return card && {
        card, place,
        onAct: (act) => {
            const tells = standing.press(act);
            again(0);
            if (tells) void tell(act, card.view)?.then((said) => { if (!said) nobodyAnswers(); });
        },
    };
}

/** Somebody is on it, with the pointer or with the keyboard. Whoever has pressed something here with the mouse and gone on is not. */
function isHeld(place: Element | null): boolean {
    return place !== null && (place.matches(":hover") || (document.hasFocus() && place.querySelector(":focus-visible") !== null));
}

/** How a step stands, for those who listen, where only its ring shows it. Whatever else became of one, its own words say. */
const SPOKEN: Readonly<Partial<Record<StepView["state"], string>>> = { working: "in progress", done: "done" };

const THERE: ReadonlySet<StepView["state"]> = new Set(["done", "yours"]);

/**
 * The one suggestion there is, in every phase of its life. All words and states
 * come from the daemon; pressing only says so, and the next document tells what
 * became of it.
 */
export function Slip({ card, onAct, place }: Shown) {
    const { view, main, note, over, trouble } = card;
    const [open, setOpen] = useState(false);
    const bar = useRef<HTMLDivElement>(null), room = useRef({}), was = useRef(over);
    // When its time is over somebody's pointer is here, and nothing may move under it.
    if (over !== was.current) room.current = over && bar.current ? roomOf(bar.current) : {};
    was.current = over;
    const steps = view.steps ?? [], why = view.why ?? [];
    return (
        <article class="slip" aria-label="Suggestion" ref={place}>
            <h2 class="title"><Phrases text={view.title} /></h2>
            {view.text && <p class="under">{view.text}</p>}
            {steps.length > 0 && (
                <ol class="stops">
                    {steps.map((step) => (
                        <li key={step.id} class={THERE.has(step.state) ? "there" : step.state}>
                            <strong>{step.text}</strong>
                            <span>{step.where}</span>
                            {SPOKEN[step.state] && <i class="unseen">, {SPOKEN[step.state]}</i>}
                        </li>
                    ))}
                </ol>
            )}
            <Place>
                <div class={over ? "bar late" : "bar"} style={room.current} ref={bar}>
                    {main && (
                        <button type="button" class={main.marked ? "press marked" : "press main"} disabled={!mayPress(main.act, card)} onClick={() => onAct(main.act)}>
                            {main.label}
                        </button>
                    )}
                    {note && <span class="under note">{note}</span>}
                    {(view.asides ?? []).map((choice) => (choice.act === "why" ? (
                        <button key="why" type="button" class="press far" aria-expanded={open} onClick={() => setOpen(!open)}>{choice.label}</button>
                    ) : (
                        <button key={choice.act} type="button" class="press" disabled={!mayPress(choice.act, card)} onClick={() => onAct(choice.act)}>
                            {choice.label}
                        </button>
                    )))}
                </div>
            </Place>
            {trouble && <p class="under trouble">{trouble}</p>}
            {open && why.length > 0 && <ul class="facts">{why.map((fact) => <li key={fact}>{fact}</li>)}</ul>}
        </article>
    );
}

/** How far the button reaches, and how far what is said beside it. */
function roomOf(bar: Element): Record<string, string> {
    const { left } = bar.getBoundingClientRect();
    const reach = (parts: string): string => `${Math.max(0, ...[...bar.querySelectorAll(parts)].map((part) => part.getBoundingClientRect().right - left))}px`;
    return { "--button": reach(".main, .marked"), "--room": reach(".main, .marked, .note") };
}
