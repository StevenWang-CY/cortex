/**
 * Tells Cortex what somebody has in front of them in this browser or editor, so that
 * nobody has to be asked for it again and again.
 *
 * It is said when that changes and never by the clock, at most once a second, and the last
 * of it always. Nothing is said while Cortex does not listen: before it is met, and while
 * it is paused. It forgets over a pause what it had heard. So when it listens again it is
 * told what is in front then, also if that is nothing.
 */
import type { DayView, InFront } from "../generated/cortex_schemas";

const BETWEEN_MS = 1_000;

/** Whether Cortex is paused. While it only is quiet, it says nothing by itself, but the day goes on. */
export function isPaused({ quieted }: Pick<DayView, "quieted">): boolean {
    return !!quieted && quieted.kind !== "quiet";
}

export class Front {
    private now: InFront = {};
    /** The last word that Cortex has. Null if it has none. */
    private heard: string | null = null;
    private listening = false;
    private said = Number.NEGATIVE_INFINITY;
    private later: ReturnType<typeof setTimeout> | undefined;

    /** `say` sends it. False if Cortex cannot hear it. `news` is what of a word makes it another one. */
    constructor(private readonly say: (front: InFront) => boolean, private readonly news: (front: InFront) => object = (front) => front) {}

    /** This is in front from now on. `{}` if the window itself is not, or if it is nobody's business. */
    is(front: InFront): void {
        this.now = front;
        this.tell();
    }

    /** Whether Cortex is there, and not paused. */
    listens(yes: boolean): void {
        if (yes === this.listening) return;
        this.listening = yes;
        this.heard = null;
        clearTimeout(this.later);
        this.later = undefined;
        this.tell();
    }

    private tell(): void {
        const text = JSON.stringify(this.news(this.now));
        if (!this.listening || this.later !== undefined || text === this.heard) return;
        const wait = this.said + BETWEEN_MS - performance.now();
        if (wait > 0) {
            this.later = setTimeout(() => {
                this.later = undefined;
                this.tell();
            }, wait);
        } else if (this.say(this.now)) {
            this.heard = text;
            this.said = performance.now();
        }
    }
}
