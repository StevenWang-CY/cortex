/**
 * Writes what the pages draw.
 *
 * It is the only one who writes the snapshot and the day, so the pages can
 * follow them without ever asking anybody. Everybody else only says what has
 * happened. What that makes of the snapshot is worked out anew each time, and
 * written if it is another one than before.
 */
import { clock } from "@shared/ui/clock";
import { isPaused } from "@shared/wire/front";
import { hours24 } from "../../between/hours";
import { DAY, type DayView, type Link, NEW_TAB, type Snapshot, SNAPSHOT, type Stay, type SuggestionView } from "../../between/snapshot";
import { standing } from "../../between/standing";
import { nameOf } from "../address";
import type { State } from "../connection/connection";
import * as disk from "../disk";
import type { Stance } from "../focus/focus";
import { NAMES } from "../focus/sites";
import type { Phase, Trouble } from "../lifecycle/lifecycle";
import { once } from "../once";
import { Turns } from "../turns";
import { readDay, readSuggestion } from "./documents";
import { Slot } from "./slot";
import { waiting } from "./words";

/** If there is no day after this time, Cortex does not know what a day is. It is of another age than this extension. */
const SILENCE_MS = 10_000;

/** What is known about Cortex itself. */
export interface Standing {
    readonly connection: State;
    readonly phase: Phase;
    readonly trouble: Trouble;
    /** The app has introduced itself to this browser. */
    readonly linked: boolean;
}

/** Where Cortex stands. While that is being found out, it stands where it stood. */
export function linkOf({ connection, phase, linked }: Standing, spoken: "yes" | "not yet" | "never", before: Link): Link {
    if (phase === "stopping") return "stopping";
    if (connection === "open" && spoken !== "not yet") return spoken === "yes" ? "up" : "outdated";
    if (phase === "starting") return "starting";
    if (connection === "opening" || connection === "open") return before;
    if (connection === "closed") return linked ? "down" : "unlinked";
    return connection;
}

interface Ports {
    /** How "Stay on this" stood before this worker began. Without that, nothing is said about it. */
    readonly before: () => Promise<Stance>;
    /** This is how the day stands now, as Cortex has it. It is said at once, also if the disk takes its time. */
    readonly took: (day: DayView) => void;
}

export class View {
    private standing: Standing = { connection: "opening", phase: "idle", trouble: null, linked: true };
    private link: Link = "unknown";
    /** Whether Cortex has said how the day stands, since the line was opened. */
    private spoken: "yes" | "not yet" | "never" = "not yet";
    private silence: ReturnType<typeof setTimeout> | undefined;
    private day: DayView | null = null;
    private suggestion: SuggestionView | null = null;
    private stance: Stance = { staying: null, always: [], own: [] };
    /** The latest revision of each document since Cortex was met. A new process counts anew. */
    private seen = { day: -1, suggestion: -1 };
    /** What the toolbar shows. */
    private worn = "";

    private readonly ui = new Slot<Snapshot>(SNAPSHOT);
    private readonly turns = new Turns("nothing could be shown");

    constructor(private readonly ports: Ports) {}

    private readonly open = once(async () => {
        const [shown, { [DAY]: day }, stance] = await Promise.all([this.ui.read(), disk.read(DAY), this.ports.before()]);
        this.link = (shown as Snapshot | undefined)?.link ?? "unknown";
        this.suggestion = (shown as Snapshot | undefined)?.suggestion ?? null;
        this.day = readDay(day);
        this.stance = stance;
    });

    // -- what others want to know ------------------------------------------------------

    /** Cortex is paused, or the day was ended. */
    async held(): Promise<boolean> {
        await this.open();
        return this.isHeld;
    }

    /** Whether Cortex itself offers this page to carry on with. */
    async offers(address: string): Promise<boolean> {
        await this.open();
        return (this.day?.pick_up ?? []).some(({ href }) => !!href && nameOf(href) === nameOf(address));
    }

    // -- what the owners say -------------------------------------------------------------

    /** Cortex can hear us. It sends its documents now, and what we have of the last suggestion no longer counts. */
    met(): Promise<void> {
        clearTimeout(this.silence);
        this.silence = setTimeout(() => { void this.next(async () => { if (this.spoken === "not yet") this.spoken = "never"; }); }, SILENCE_MS);
        this.seen.day = -1;
        return this.next(async () => {
            this.seen.suggestion = -1;
            this.suggestion = null;
        });
    }

    stands(standing: Standing): Promise<void> {
        return this.next(async () => {
            this.standing = standing;
            if (standing.connection === "open" || standing.connection === "opening") return;
            clearTimeout(this.silence);
            this.spoken = "not yet";
            // Nobody can say yes to a suggestion while nobody listens.
            this.suggestion = null;
        });
    }

    async today(payload: unknown): Promise<void> {
        const day = readDay(payload);
        if (!day || day.rev <= this.seen.day) return;
        this.seen.day = day.rev;
        this.ports.took(day);
        await this.turns.next(async () => {
            // Another has come while the disk took its time, and says all of it.
            if (day.rev < this.seen.day) return;
            try {
                await this.show(async () => {
                    this.day = day;
                    this.spoken = "yes";
                }, () => disk.write({ [DAY]: day }));
            } catch (error) {
                // It may come once more.
                if (this.seen.day === day.rev) this.seen.day -= 1;
                throw error;
            }
        });
    }

    suggests(payload: unknown): Promise<void> {
        return this.next(async () => {
            const suggestion = readSuggestion(payload);
            if (!suggestion || suggestion.rev <= this.seen.suggestion) return;
            this.seen.suggestion = suggestion.rev;
            this.suggestion = suggestion.phase === "gone" ? null : suggestion;
        });
    }

    stays(stance: Stance): Promise<void> {
        return this.next(async () => { this.stance = stance; });
    }

    /** Nothing is shown of the day until Cortex says anew how it stands. */
    forget(): Promise<void> {
        return this.turns.surely(() => this.show(async () => {
            this.day = null;
            this.suggestion = null;
        }, () => disk.write({ [DAY]: undefined })));
    }

    /** Whether a new tab shows the day, or what the browser itself would show. */
    newTab(wanted: boolean): Promise<void> {
        return this.turns.next(async () => {
            const { [NEW_TAB]: before = true } = await disk.read(NEW_TAB);
            if (before !== wanted) await disk.write({ [NEW_TAB]: wanted });
        });
    }

    // -- internals ---------------------------------------------------------------------

    private next(note: () => Promise<void>, then?: () => Promise<void>): Promise<void> {
        return this.turns.next(() => this.show(note, then));
    }

    /** Take note of something, and show what follows from it. The snapshot goes first: when words are to go, it says so. */
    private async show(note: () => Promise<void>, then: () => Promise<void> = () => Promise.resolve()): Promise<void> {
        await this.open();
        await note();
        this.link = linkOf(this.standing, this.spoken, this.link);
        await this.ui.write(this.snapshot());
        try {
            await then();
        } finally {
            await this.wear();
        }
    }

    private get isHeld(): boolean {
        return this.link === "up" && this.day !== null && isPaused(this.day);
    }

    private snapshot(): Snapshot {
        const { link, standing: { trouble }, day, suggestion, stance: { staying, always, own } } = this;
        const stay = this.stay();
        const sites = [...NAMES, ...own].map((name) => ({ name, waits: always.includes(name) ? "never" : staying?.opened.includes(name) ? "once" : "yes" } as const));
        return {
            link, trouble,
            hide_words: link === "unknown" || day?.hide_words === true,
            suggestion: link === "up" && day?.hide_words !== true ? suggestion : null,
            stay, sites, waiting: waiting(sites.filter(({ waits }) => waits === "yes").length, stay && stay.until),
        };
    }

    private stay(): Stay | null {
        const { stance: { staying }, day } = this;
        if (!staying || this.isHeld) return null;
        return { until: staying.ends === null ? "" : clock(staying.ends, hours24(day)), ends: staying.ends };
    }

    /** The mark in the toolbar parts into two bars while nothing is measured, as it does everywhere else. Its title says why. */
    private async wear(): Promise<void> {
        const why = this.isHeld ? `Cortex. ${this.day?.quieted?.title ?? ""}` : standing({ link: this.link, trouble: this.standing.trouble })?.title;
        const mark = why === undefined ? "" : "paused-", title = why ?? "Cortex";
        if (this.worn === mark + title) return;
        await chrome.action.setIcon({ path: { 16: `icons/${mark}16.png`, 32: `icons/${mark}32.png` } });
        await chrome.action.setTitle({ title });
        this.worn = mark + title;
    }
}
