/**
 * Tells Cortex which page is in front in this browser, as soon as it is another one:
 * what `context.ts` says of every tab, and no more. While another program is in
 * front, or a private window, it says that there is nothing.
 *
 * Chrome says when that changes, so nobody looks again and again. Nobody looks at
 * all while Cortex does not want to hear it: before it is met, and while it is
 * paused.
 */
import type { InFront } from "@shared/generated/cortex_schemas";
import { Front } from "@shared/wire/front";
import { describe, type Draws } from "./context";

/** By then a page has found its title. Many have none of their own yet when they have loaded. */
const SETTLED_MS = 10_000;

type Change = Pick<chrome.tabs.OnUpdatedInfo, "url" | "title" | "status">;

export class Whereabouts {
    private readonly front: Front;
    private wanted = false;
    /** To look takes a moment. Only what was looked at last counts. */
    private looks = 0;
    /** The tab that came last, or went to another page last, and until when its title may still be on its way. */
    private latest = { tab: -1, settles: 0 };

    /** `say` sends it. False if Cortex cannot hear it. */
    constructor(say: (front: InFront) => boolean, private readonly draws: Draws) {
        this.front = new Front(say, withoutPage);
    }

    /** Whether Cortex is there, and not paused. It then hears at once what is in front. */
    wants(yes: boolean): void {
        if (yes === this.wanted) return;
        this.wanted = yes;
        if (yes) void this.look();
        else this.front.listens(false);
    }

    /** Another window may be in front now, or none. */
    async look(): Promise<void> {
        if (!this.wanted) return;
        const mine = this.looks += 1;
        let front: InFront;
        try {
            front = await inFront(this.draws);
        } catch {
            // Somebody is dragging a tab. That is no reason to say that there is none.
            return;
        }
        if (mine !== this.looks || !this.wanted) return;
        this.front.is(front);
        this.front.listens(true);
    }

    /** This tab has come to the front, or shows another page there. */
    comes(tab: number): void {
        this.latest = { tab, settles: performance.now() + SETTLED_MS };
        void this.look();
    }

    /**
     * Something about a tab in front is new. What a page makes of its title once it has
     * settled is no news, for some of them count letters in there. Cortex asks for all
     * open tabs after every word.
     */
    changes(tab: number, { url, title, status }: Change): void {
        const settles = tab === this.latest.tab && performance.now() < this.latest.settles;
        if (url !== undefined) this.comes(tab);
        else if (status === "complete" || (title !== undefined && settles)) void this.look();
    }
}

/** Some pages write into their address all the time. As long as nothing else has changed, nobody sees another page. */
function withoutPage({ tab }: InFront): object {
    return { ...tab, page: "" };
}

/** Throws if the browser cannot tell. */
async function inFront(draws: Draws): Promise<InFront> {
    // Without a window there is no last one either.
    const window = await chrome.windows.getLastFocused().catch(() => null);
    if (!window?.focused) return {};
    const [tab] = await chrome.tabs.query({ active: true, windowId: window.id });
    return !tab || tab.incognito ? {} : { tab: await describe(tab, draws) };
}
