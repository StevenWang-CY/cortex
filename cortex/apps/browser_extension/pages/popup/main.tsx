import { render } from "preact";
import { pressOnce } from "@shared/ui/once";
import { type Press, tell } from "../../between/messages";
import type { SuggestionView } from "../../between/snapshot";
import { standing } from "../../between/standing";
import { help, look } from "../press";
import { follow, hidesWords, type Stored } from "../stored";
import { asOf, hasSomethingToStayOn } from "../today";
import { Popup } from "./page";

const root = document.getElementById("app") ?? document.body;
let latest: Stored | null = null;
let over = 0;

function draw(): void {
    clearTimeout(over);
    if (!latest) return;
    const { ui, day } = latest, now = Date.now();
    const today = asOf(day, now), suggestion = present(ui.suggestion, now);
    if (suggestion?.ends) over = window.setTimeout(draw, suggestion.ends - now);
    const say = (message: Press) => { void tell(message); };
    render(
        <Popup
            apart={standing(ui)} unknown={ui.link === "unknown"} hidden={hidesWords(latest)} day={today} suggestion={suggestion}
            staying={ui.stay !== null && ui.link !== "unknown"} couldStay={hasSomethingToStayOn(today, now)} waiting={ui.waiting} sites={ui.sites}
            onAct={(act) => {
                if (!suggestion) return;
                // What was on the screen when it was pressed is what the person agrees to.
                const { id, rev, manifest_sha256, step_ids } = suggestion;
                say({ type: "suggestion", act: { id, rev, act, manifest_sha256, step_ids } });
            }}
            onPause={(act) => { say({ type: "pause", act }); }}
            onPick={(act) => { say({ type: "pick up", act }); }}
            onGoal={(title) => { say({ type: "goal", title }); }}
            onStay={(minutes) => { say({ type: "stay", minutes }); }}
            onSite={(name, waits) => { say({ type: "site", name, waits }); }}
            onHelp={help}
        />,
        root,
    );
}

/** A suggestion is put away when its time is over, also if nobody says so. */
function present(suggestion: SuggestionView | null, now: number): SuggestionView | null {
    return suggestion?.ends && suggestion.ends <= now ? null : suggestion;
}

pressOnce(document);
void follow((stored) => {
    latest = stored;
    draw();
});
void look();
