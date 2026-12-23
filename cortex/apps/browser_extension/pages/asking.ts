import { useState } from "preact/hooks";

interface Open<Question> {
    readonly question: Question;
    readonly while: string;
    over: boolean;
}

/**
 * The question that is open on a page, if there is one. It belongs to how things stand
 * when it is asked. If that changes, it is over, and it does not come back by itself when
 * things stand again as they did.
 */
export function useAsking<Question>(stands: string): readonly [asking: Question | null, ask: (question: Question | null) => void] {
    const [open, setOpen] = useState<Open<Question> | null>(null);
    if (open && open.while !== stands) open.over = true;
    return [
        open && !open.over ? open.question : null,
        (question) => { setOpen(question === null ? null : { question, while: stands, over: false }); },
    ];
}
