import { Brand } from "@shared/ui/mark";
import { Headline } from "../headline";

interface Props {
    site: string;
    /** The site waits. Null: not any more, or not at this moment. */
    waits: {
        /** What the person wanted to stay on. Empty if they did not say, or if somebody else may be looking on. */
        readonly goal: string;
        readonly until: string;
    } | null;
    /** Why it does not wait, if there is something to say about that. */
    why: string;
    /** Nothing is measured. */
    still: boolean;
    /** There is a page to go on to. */
    leads: boolean;
    onBack: () => void;
    onThrough: () => void;
    onAlways: () => void;
}

/**
 * Stands in for a site the person asked to be kept from. It never replaces a page
 * they were already on, it never goes anywhere by itself, and the way through is
 * one click, in plain sight. Both ways keep their places when the time is over.
 */
export function Away({ site, waits, why, still, leads, onBack, onThrough, onAlways }: Props) {
    const line = waits ? `${site} can wait${waits.until && ` until ${waits.until}`}.${waits.goal && " You asked Cortex to say so."}` : why;
    return (
        <>
            <header><Brand held={still} /></header>
            <main>
                <section>
                    <Headline text={waits ? waits.goal || "You asked to stay on this." : `${site} no longer waits.`} />
                    {line && <p>{line}</p>}
                    <div class="bar">
                        <button type="button" class={waits || !leads ? "press main" : "press"} onClick={onBack}>Go back</button>
                        {leads && (
                            <button type="button" class={waits ? "press" : "press main"} onClick={onThrough}>
                                {waits ? "Open it anyway" : `Go on to ${site}`}
                            </button>
                        )}
                        {leads && waits && <button type="button" class="press always" onClick={onAlways}>Always let this site through</button>}
                    </div>
                </section>
            </main>
        </>
    );
}
