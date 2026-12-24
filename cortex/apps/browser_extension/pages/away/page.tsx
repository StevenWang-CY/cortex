import { Brand } from "@shared/ui/mark";
import type { DayView } from "../../between/snapshot";
import { Day } from "../day";
import { Headline } from "../headline";

interface Props {
    site: string;
    /** The browser has just started. In a moment it will be known whether anybody waits for anything. */
    unknown: boolean;
    /** The site waits. Null: not any more, or not at this moment. */
    waits: {
        /** What the person wanted to stay on. Empty if they did not say, or if somebody else may be looking on. */
        readonly goal: string;
        readonly until: string;
    } | null;
    /** Why it does not wait, if there is something to say about that. */
    why: string;
    /** As on a new tab: only its lines if somebody else may be looking on, and nobody can say where it stands while Cortex is not there. */
    day: DayView;
    hidden: boolean;
    apart: boolean;
    width: number;
    /** Nothing is measured. */
    still: boolean;
    /** There is a page to go on to. */
    leads: boolean;
    onBack: () => void;
    onThrough: () => void;
    onAlways: () => void;
}

/**
 * Stands in for a site the person asked to be kept from: the new tab, with something else to press.
 * So until when they stay is on the line of their day. It never replaces a page they were already on,
 * it never goes anywhere by itself, and the way through is one click, in plain sight.
 */
export function Away({ site, unknown, waits, why, day, hidden, apart, width, still, leads, onBack, onThrough, onAlways }: Props) {
    const line = waits ? `${site} can wait${waits.until && ` until ${waits.until}`}.${waits.goal && " You asked Cortex to say so."}` : why;
    return (
        <>
            <header><Brand held={still} /></header>
            <main>
                {unknown ? <h1 class="unseen">{site}</h1> : (
                    <section class="now">
                        <Headline text={waits ? waits.goal || "You asked for no distractions." : `${site} is open again.`} />
                        {line && <p>{line}</p>}
                        <div class="bar">
                            {leads && !waits && <button key="on" type="button" class="press main" onClick={onThrough}>Go on to {site}</button>}
                            <button key="back" type="button" class={waits || !leads ? "press main" : "press"} onClick={onBack}>Go back</button>
                            {leads && waits && (
                                <>
                                    <button type="button" class="press" onClick={onThrough}>Open it anyway</button>
                                    <button type="button" class="press always" onClick={onAlways}>Always let this site through</button>
                                </>
                            )}
                        </div>
                    </section>
                )}
                <Day table={apart ? { ...day.table, now: null } : day.table} hidden={hidden} width={width} hours24={day.hours24} held={still} />
            </main>
        </>
    );
}
