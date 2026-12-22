/**
 * A button that asks one question. The answers are buttons too, so choosing is
 * doing; there is nothing to confirm, because every answer can be taken back
 * with one press.
 */
export function Ask<Answer>({ label, question, answers, never, main = false, disabled = false, open, onOpen, onAnswer }: {
    label: string;
    /** For those who listen. */
    question: string;
    answers: readonly (readonly [text: string, answer: Answer])[];
    /** The way out. */
    never: string;
    main?: boolean;
    disabled?: boolean;
    open: boolean;
    onOpen: (open: boolean) => void;
    onAnswer: (answer: Answer) => void;
}) {
    if (!open) {
        return <button type="button" class={main ? "press main" : "press"} disabled={disabled} onClick={() => onOpen(true)}>{label}</button>;
    }
    const leave = (event: KeyboardEvent) => {
        if (event.key !== "Escape") return;
        event.preventDefault();
        onOpen(false);
    };
    return (
        <div class="bar answers" role="group" aria-label={question} onKeyDown={leave}>
            {answers.map(([text, answer], index) => (
                <button
                    key={text} type="button" class="press" ref={index ? undefined : focus}
                    onClick={() => {
                        onOpen(false);
                        onAnswer(answer);
                    }}
                >
                    {text}
                </button>
            ))}
            <button type="button" class="press far" onClick={() => onOpen(false)}>{never}</button>
        </div>
    );
}

function focus(button: HTMLButtonElement | null): void {
    button?.focus();
}
