import { render } from "preact";
import { pressOnce } from "@shared/ui/once";
import { isPaused } from "@shared/wire/front";
import { type Press, tell } from "../../between/messages";
import { isStill, standing } from "../../between/standing";
import { onTheWeb } from "../../worker/address";
import { siteOf } from "../../worker/focus/sites";
import { keepTime } from "../keep-time";
import { follow, hidesWords, type Stored } from "../stored";
import { asOf } from "../today";
import { Away } from "./page";

const root = document.getElementById("app") ?? document.body;

/** Where the tab was going, if that is one of the sites that can wait. */
const to = onTheWeb(new URLSearchParams(location.search).get("to") ?? undefined)?.href;
/** Its name. Of a site that somebody has named themselves only the worker knows, so that comes with the first look. */
let site = siteOf(to);

/** What this page has to know when somebody comes back to it. The tab's history keeps it. */
interface Kept {
    /**
     * How many pages this tab had shown before the site. Our page was put at the
     * end of its history, right behind the site, so on the first look the length
     * tells. Less than nothing means that there is no site behind: somebody has
     * opened our page by itself.
     */
    readonly before: number;
    /** When the time was to be over, as far as this page has heard. */
    readonly ends: number | null;
}
let kept: Kept = (history.state as Kept | null) ?? { before: history.length - 2, ends: null };
keep(kept);

function keep(now: Kept): void {
    kept = now;
    history.replaceState(now, "");
}

let latest: Stored | null = null;
/** Somebody has pressed the way on. The page stays as it is until they are there. */
let leaving = false;

function draw(): void {
    if (!latest || leaving) return;
    const { ui, day } = latest, { stay } = ui, unknown = ui.link === "unknown", hidden = hidesWords(latest);
    site ??= siteOf(to, ui.sites.map((one) => one.name));
    const name = site ?? "This page", wanted = site && to ? to : null;
    if (stay && stay.ends !== kept.ends) keep({ ...kept, ends: stay.ends });
    const waits = stay !== null && !ui.sites.some((one) => one.name === site && one.waits !== "yes");
    if (!unknown) document.title = waits ? `${name} can wait` : `${name} is open again`;
    render(
        <Away
            site={name} unknown={unknown} waits={waits ? { goal: hidden || !day?.title_is_goal ? "" : day.title, until: stay.until } : null}
            day={asOf(day, Date.now(), waits ? stay : null)} apart={standing(ui) !== null} hidden={hidden} width={document.documentElement.clientWidth}
            why={stay ? "" : whyNot(latest)} still={isStill(ui, day)} leads={wanted !== null}
            onBack={back}
            onThrough={() => { through(waits && wanted ? { type: "anyway", url: wanted } : null); }}
            onAlways={() => { through(site ? { type: "site", name: site, waits: false } : null); }}
        />,
        root,
    );
}

function whyNot({ ui, day }: Stored): string {
    if (ui.link === "up" && day?.quieted && isPaused(day)) return `${day.quieted.title}.`;
    return kept.ends !== null && kept.ends <= Date.now() ? "The time is over." : "";
}

/** Through to the site, once the worker knows why. It is one step back, and going there leaves no second copy of it behind. */
function through(first: Press | null): void {
    leaving = true;
    void (first ? tell(first) : Promise.resolve(true)).then(() => {
        if (kept.before >= 0) history.back();
        else if (site && to) location.replace(to);
    });
}

function back(): void {
    if (kept.before > 0) history.go(-2);
    else void tell({ type: "back" });
}

pressOnce(document);
void follow((stored) => {
    latest = stored;
    draw();
});
keepTime(draw);
// The browser may have kept the whole page while somebody was at the site.
addEventListener("pageshow", ({ persisted }) => {
    if (!persisted) return;
    leaving = false;
    draw();
});
