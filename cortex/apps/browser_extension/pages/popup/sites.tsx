import { useEffect, useRef, useState } from "preact/hooks";
import { Place } from "@shared/ui/place";
import { Trouble } from "@shared/ui/trouble";
import type { Site } from "../../between/snapshot";

const WORDS: Readonly<Record<Site["waits"], string>> = { yes: "", once: "open now", never: "let through" };

interface Props {
    /** "Eleven sites wait until 16:20." */
    waiting: string;
    sites: readonly Site[];
    open: boolean;
    /** The site of the tab this was opened on, if that is none of these. */
    here: string;
    onOpen: (open: boolean) => void;
    onSite: (name: string, waits: boolean) => void;
    /** False if nobody can tell which site is meant. */
    onAnother: (address: string) => Promise<boolean>;
}

/** How many sites wait, and on a press which ones. Another press lets one of them through for good, or takes that back. */
export function Sites({ waiting, sites, open, here, onOpen, onSite, onAnother }: Props) {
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
                            <li key={name} class={name.includes(".") ? "own" : undefined}>
                                <button type="button" class="line" onClick={() => { onSite(name, waits !== "yes"); }}>
                                    <strong>{name}</strong>
                                    <span>{WORDS[waits] || <i class="unseen">waits</i>}</span>
                                </button>
                            </li>
                        ))}
                    </ul>
                    <p class="aside">Press one to always let it through, or to let it wait again.</p>
                    <Another here={here} onAnother={onAnother} />
                    <div class="bar foot">
                        <button type="button" class="press main" onClick={() => { onOpen(false); }}>Done</button>
                    </div>
                </div>
            )}
        </Place>
    );
}

/** One more that is to wait. Whoever opened this on a site that keeps them from their work finds it here already. */
function Another({ here, onAnother }: Pick<Props, "here" | "onAnother">) {
    const field = useRef<HTMLInputElement>(null), [trouble, setTrouble] = useState("");
    // The browser says a moment later where they are. What somebody has begun to write goes before that.
    useEffect(() => { if (field.current?.value === "") field.current.value = here; }, [here]);
    return (
        <form
            class="another"
            onSubmit={(event) => {
                event.preventDefault();
                const { current } = field;
                if (!current) return;
                const typed = current.value;
                if (typed.trim() === "") { current.focus(); return; }
                void onAnother(typed).then((known) => {
                    setTrouble(known ? "" : "That isn’t the address of a site.");
                    // Meanwhile somebody may have gone on to the next one.
                    if (known && current.value === typed) current.value = "";
                    current.focus();
                });
            }}
        >
            <input
                ref={field} type="text" inputMode="url" placeholder="Another site" aria-label="Another site" defaultValue={here}
                autocomplete="off" autocapitalize="off" spellcheck={false}
            />
            <button type="submit" class="press">Let it wait</button>
            <Trouble words={trouble} />
        </form>
    );
}
