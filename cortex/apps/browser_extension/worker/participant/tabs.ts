/**
 * Everything Cortex can change in this browser, and how it takes it back: open a
 * page, open a search, bring a tab forward.
 */
import type { ManifestAction } from "@shared/generated/cortex_schemas";
import type { Inverse } from "@countermand/journal";
import type { Effects, Gone, Left, Stuck, Undone } from "@countermand/participant";
import { inTime } from "@shared/wire/in-time";
import type { Undoing } from "./closing";
import { close, follow, lookFor, open, type Opened, type Step, toOpen } from "./opened";
import { lookAt, putBack, raise, type Raised } from "./raised";

/** Every other command waits for the one at hand, and the browser may never come back from a call. */
const PATIENCE_MS = 10_000;

interface Ports {
    /** Names this run of the browser. */
    readonly run: () => Promise<string>;
    /** This tab is about to be sent to its page. */
    readonly opening: (tab: number) => void;
    readonly undoing: () => Undoing;
}

export function tabEffects({ run, opening, undoing }: Ports): Effects<ManifestAction> {
    /** The pages Chrome is still opening. They may appear after nobody waits for them any more. */
    const underWay = new Set<string>();
    return {
        async prepare(act) {
            const now = await run();
            return inTime(act.capability === "highlight_tab" ? lookAt(act, now) : toOpen(act, now), PATIENCE_MS);
        },
        async make(_act, inverse, amend) {
            const wanted = read(inverse);
            if (wanted.kind === "raised") return inTime(raise(wanted), PATIENCE_MS);
            let late = false;
            // Whoever is late finds that it can no longer be written down, and closes the tab again.
            const note = async (better: Inverse): Promise<void> => {
                if (late) throw new Error("nobody waits for this tab any more");
                await amend(better);
            };
            underWay.add(wanted.marker);
            try {
                return await inTime(open(wanted, note, opening).finally(() => { underWay.delete(wanted.marker); }), PATIENCE_MS);
            } finally {
                late = true;
            }
        },
        async find(inverse) {
            const wanted = read(inverse);
            if (wanted.kind === "raised") return { kind: "standing", inverse };
            if (underWay.has(wanted.marker)) throw new Error("the browser is still opening it");
            return inTime(lookFor(wanted, await run()), PATIENCE_MS);
        },
        async undo(inverse, asked) {
            const made = read(inverse), now = await run();
            return inTime<Undone | Gone | Left | Stuck>(made.kind === "tab" ? close(made, asked, now, undoing()) : putBack(made, asked, now), PATIENCE_MS);
        },
    };
}

/** What is known of a change after this step, if the tab is ours and that is something new. */
export async function after(step: Step, inverse: Inverse): Promise<Inverse | null> {
    const made = read(inverse);
    return made.kind === "tab" ? inTime(follow(made, step), PATIENCE_MS) : null;
}

/** The journal keeps what the parts wrote themselves. */
function read(inverse: Inverse): Opened | Raised {
    if (inverse.kind !== "tab" && inverse.kind !== "raised") throw new Error("this is not about a tab");
    return inverse as Opened | Raised;
}
