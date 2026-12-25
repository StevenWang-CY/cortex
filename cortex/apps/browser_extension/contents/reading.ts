/**
 * Tells Cortex how far somebody is on a page of a learning site, so that they
 * can go on there later. It shows nothing and changes nothing on the page.
 *
 * It looks every fifteen seconds while the page is in front, and not at all
 * while it is hidden.
 */
import { type Reading, tell } from "../between/messages";
import { isPrivate } from "../worker/activity/clean";
import { Clock, isAlone } from "./clock";
import { type Site, siteAt } from "./sites";

const LOOK_MS = 15_000;
/** Before that somebody has only passed by. */
const STAYED_S = 5;

export class Reader {
    private site: Site | null = null;
    private address = "";
    private since = 0;
    private readonly clock = new Clock(LOOK_MS, () => { this.report(); }, () => { this.report(); });

    start(): void {
        // The browser says when a page changes its address without loading anew:
        // `navigate` before it happens, `currententrychange` after.
        navigation.addEventListener("navigate", ({ destination }) => { if (pageAt(destination.url) !== this.address) this.report(); });
        navigation.addEventListener("currententrychange", () => { this.arrive(); });
        this.arrive();
    }

    /** A visit begins with a new page. A new place on the same page is not one, and some sites write one with every line that is read. */
    private arrive(): void {
        const address = pageAt(location.href);
        if (address === this.address) return;
        this.address = address;
        this.site = isPrivate(address) ? null : siteAt(location);
        if (this.site) this.begin();
        else this.clock.stop();
    }

    private begin(): void {
        this.since = Date.now();
        this.clock.start();
    }

    /** What Cortex does not take was read while it was paused, or before everything was erased. So the visit begins anew. */
    private report(): void {
        const reading = isAlone() ? null : this.read();
        if (!reading) return;
        void tell({ type: "reading", reading }).then((taken) => { if (!taken && !isAlone() && reading.since === this.since) this.begin(); });
    }

    private read(): Reading | null {
        const { site, since } = this;
        const seconds = Math.round(this.clock.seconds);
        if (!site || seconds < STAYED_S || asksForPassword()) return null;
        const place = site.place();
        const title = document.title.replace(/^\(\d+\) /, "").replace(site.tail ?? /$^/, "");
        return place && { site: site.name, what: site.what, title, url: this.address + location.hash, place, seconds, since };
    }
}

/** An address without the place in the page. */
function pageAt(address: string): string {
    const { origin, pathname, search } = new URL(address);
    return origin + pathname + search;
}

function asksForPassword(): boolean {
    const field = document.querySelector<HTMLInputElement>('input[type="password"]');
    return !!field && field.offsetWidth > 0;
}

if (!chrome.extension.inIncognitoContext) new Reader().start();
