/**
 * How it stands with a suggestion on a page: the latest document, and what the person has
 * done about it. The twin of `cortex/apps/desktop_shell/views/suggestion/model.py`. On a
 * page it takes the place of the day, so nobody has to call one back that was put away.
 *
 * There is no clock in here. Whoever asks says what time it is.
 */
import type { Choice, SuggestionView } from "../generated/cortex_schemas";

export type Act = Choice["act"];

/** So long one whose time is over waits for somebody who is still on it. */
const PATIENCE_MS = 60_000;
/** A timer stands still while the Mac sleeps, so it is never set for longer than this. */
const LONGEST_MS = 60_000;
/** So often somebody is looked for who may have gone from it. */
const HELD_MS = 500;

/** What stands where a button was, once nobody can press it any more. */
const TOO_LATE: Readonly<Partial<Record<Act, string>>> = { do: "It is over.", undo: "Too late to undo." };
export const NO_ANSWER = "Cortex didn’t answer.";

const CHANGES: ReadonlySet<Act> = new Set<Act>(["do", "undo"]);
/** What is pressed here has to be done elsewhere, and the next document says what came of it. */
const ASKS: ReadonlySet<Act> = new Set<Act>([...CHANGES, "ask"]);
/** The phases in which it is being done. */
const AT_WORK: readonly SuggestionView["phase"][] = ["working", "undoing"];

/** What there is to draw. */
export interface Card {
    readonly view: SuggestionView;
    readonly main: Choice | null;
    readonly note: string;
    /** For the answer to the last press. Until it is there, `main` cannot be pressed. */
    readonly waits: boolean;
    /** There is nothing left to decide, and somebody is still on it. */
    readonly over: boolean;
    /** What became of the last press, if nothing did. */
    readonly trouble: string;
}

/** A press that asks for something is made once, and as long as there is something to decide. */
export function mayPress(act: Act, { waits, over }: Card): boolean {
    return !ASKS.has(act) || !(waits || over);
}

export class Standing {
    private view: SuggestionView | null = null;
    /** That to one of `ASKS`, if it was pressed on this very document. */
    private answer: "" | "awaited" | "missing" = "";
    /** What was pressed changes something. */
    private agreed = false;
    private gone = false;
    private ends: number | null = null;
    /** Which one the person wants to see no more of, and in which phases. */
    private away: { readonly id: string; readonly phases: readonly SuggestionView["phase"][] } | null = null;

    // -- what happens --------------------------------------------------------------

    /** The suggestion there is now, or none any more. A page may say the same many times. */
    hear(view: SuggestionView | null, now: number): void {
        if (view === null) {
            if (this.view === null) return;
            const asked = this.answer !== "";
            this.answer = "";
            this.gone = true;
            this.ends = Math.min(this.ends ?? now, now);
            if (asked) this.putAway();
            return;
        }
        if (!this.gone && this.view?.id === view.id && this.view.rev === view.rev) return;
        this.view = view;
        this.answer = "";
        this.gone = false;
        this.ends = view.ends ?? null;
    }

    /**
     * Whether Cortex is to be told. A way out needs no answer: the suggestion goes at once.
     *
     * Whoever turns away from what they have just agreed to has not turned it down. It is on
     * its way, and "Not now" would only take away the suggestion that has the Undo for it. So
     * nobody is told, and what comes of it brings the suggestion back.
     */
    press(act: Act): boolean {
        if (ASKS.has(act)) {
            this.answer = "awaited";
            this.agreed = CHANGES.has(act);
            return true;
        }
        this.putAway();
        return !this.isAgreedTo;
    }

    /** The press was lost, and can be made again. */
    nobodyAnswers(): void {
        if (this.answer) this.answer = "missing";
    }

    /** To somebody who has just agreed to it, that it is being done is nothing new. */
    private putAway(): void {
        if (this.view) this.away = { id: this.view.id, phases: [this.view.phase, ...(this.isAgreedTo ? AT_WORK : [])] };
    }

    /** They have agreed to this very document. */
    private get isAgreedTo(): boolean {
        return this.answer !== "" && this.agreed;
    }

    // -- questions -----------------------------------------------------------------

    /**
     * What to draw, if anything. `held`: somebody is on it, with the pointer or with the
     * keyboard. It does not go from under them: the press that is on its way would land on
     * what is behind it.
     */
    card(now: number, held: boolean): Card | null {
        const { view, away, answer } = this, waits = answer === "awaited", over = this.isOver(now) && !waits;
        if (!view || (away?.id === view.id && away.phases.includes(view.phase))) return null;
        if (over && !(held && this.ends !== null && now < this.ends + PATIENCE_MS)) return null;
        const main = view.main ?? null, note = view.note ?? "", trouble = answer === "missing" ? NO_ANSWER : "";
        return over && main
            ? { view, main: null, note: TOO_LATE[main.act] ?? note, waits, over, trouble }
            : { view, main, note, waits, over, trouble };
    }

    /** In how many milliseconds that may be another answer, if nothing happens till then. */
    lookAgain(now: number): number | null {
        if (this.ends === null) return null;
        return this.isOver(now) ? HELD_MS : Math.min(this.ends - now, LONGEST_MS);
    }

    private isOver(now: number): boolean {
        return this.gone || (this.ends !== null && now >= this.ends);
    }
}

/** What those who listen have not heard yet. That the minutes run is none. */
export function news(before: Card | null, now: Card): string {
    const { view } = now, words = [view.title, view.text, now.main ? "" : now.note].filter(Boolean).join(" ");
    if (before?.view.id !== view.id) return view.phase === "proposed" ? `Cortex suggests: ${words}` : words;
    if (before.view.title !== view.title || before.view.text !== view.text) return words;
    const trouble = now.trouble === before.trouble ? "" : now.trouble;
    const another = before.view.phase !== view.phase || JSON.stringify(before.main) !== JSON.stringify(now.main);
    return [trouble, another && now.note !== before.note ? now.note : ""].filter(Boolean).join(" ");
}
