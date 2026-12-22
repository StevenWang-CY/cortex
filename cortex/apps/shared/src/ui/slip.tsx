import { useState } from "preact/hooks";
import type { Choice, StepView, SuggestionView } from "../generated/cortex_schemas";

export type Act = Choice["act"];

/** Said to those who listen; the others see the ring. */
const SPOKEN: Record<StepView["state"], string> = {
    proposed: "",
    working: "in progress",
    done: "done",
    undone: "undone",
    yours: "left in place",
    failed: "did not work",
    unsure: "uncertain",
};

const THERE: ReadonlySet<StepView["state"]> = new Set(["done", "yours"]);

/**
 * The one suggestion there is, in every phase of its life. All words and states
 * come from the daemon; pressing only says so, and the next document tells what
 * became of it.
 */
export function Slip({ view, onAct }: { view: SuggestionView; onAct: (act: Act) => void }) {
    const [open, setOpen] = useState(false);
    const [pressed, setPressed] = useState(-1);
    const waiting = pressed === view.rev;
    const press = (act: Act) => () => {
        if (act === "why") {
            setOpen(!open);
            return;
        }
        setPressed(view.rev);
        onAct(act);
    };
    const steps = view.steps ?? [];
    return (
        <article class="slip" aria-label="Suggestion">
            <h2 class="title">{view.title}</h2>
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
            <div class="bar">
                {view.main && (
                    <button type="button" class={view.main.marked ? "press marked" : "press main"} disabled={waiting} onClick={press(view.main.act)}>
                        {view.main.label}
                    </button>
                )}
                {view.note && <span class="under" role="status">{view.note}</span>}
                {(view.asides ?? []).map((choice) => (
                    <button
                        key={choice.act} type="button" onClick={press(choice.act)} disabled={waiting && choice.act !== "why"}
                        class={choice.act === "why" ? "press far" : "press"} aria-expanded={choice.act === "why" ? open : undefined}
                    >
                        {choice.label}
                    </button>
                ))}
            </div>
            {open && (view.why ?? []).length > 0 && (
                <ul class="facts">{(view.why ?? []).map((fact) => <li key={fact}>{fact}</li>)}</ul>
            )}
        </article>
    );
}
