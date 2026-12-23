import { Place } from "@shared/ui/place";
import type { Site } from "../../between/snapshot";

const WORDS: Readonly<Record<Site["waits"], string>> = { yes: "", once: "open now", never: "let through" };

interface Props {
    /** "Eleven sites wait until 16:20." */
    waiting: string;
    sites: readonly Site[];
    open: boolean;
    onOpen: (open: boolean) => void;
    onSite: (name: string, waits: boolean) => void;
}

/** How many sites wait, and on a press which ones. Another press lets one of them through for good, or takes that back. */
export function Sites({ waiting, sites, open, onOpen, onSite }: Props) {
    return (
        <Place>
            <p class="under"><button type="button" class="number" aria-expanded={open} onClick={() => { onOpen(!open); }}>{waiting}</button></p>
            {open && (
                <div
                    onKeyDown={(event) => {
                        if (event.key !== "Escape") return;
                        event.preventDefault();
                        onOpen(false);
                    }}
                >
                    <ul class="sites">
                        {sites.map(({ name, waits }) => (
                            <li key={name}>
                                <button type="button" class="line" onClick={() => { onSite(name, waits !== "yes"); }}>
                                    <strong>{name}</strong>
                                    <span>{WORDS[waits] || <i class="unseen">waits</i>}</span>
                                </button>
                            </li>
                        ))}
                    </ul>
                    <p class="aside">Press one to always let it through, or to let it wait again.</p>
                    <div class="bar foot">
                        <button type="button" class="press main" onClick={() => { onOpen(false); }}>Done</button>
                    </div>
                </div>
            )}
        </Place>
    );
}
