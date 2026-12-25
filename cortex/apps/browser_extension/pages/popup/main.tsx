import { render } from "preact";
import { pressOnce } from "@shared/ui/once";
import { listenHere } from "@shared/ui/said";
import { tell } from "../../between/messages";
import { standing } from "../../between/standing";
import { meant } from "../../worker/focus/sites";
import { help, look } from "../press";
import { follow, hidesWords, type Stored } from "../stored";
import { asOf } from "../today";
import { Popup } from "./page";

const root = document.getElementById("app") ?? document.body;

let latest: Stored | null = null;
/** The site of the tab on which this was opened, or nothing. */
let here = "";

function draw(): void {
    if (!latest) return;
    const { ui, day } = latest, stored = latest;
    render(
        <Popup
            apart={standing(ui)} unknown={ui.link === "unknown"} hidden={hidesWords(stored)} day={asOf(day, Date.now(), ui.stay)} suggestion={ui.suggestion}
            staying={ui.stay !== null && ui.link !== "unknown"} waiting={ui.waiting} sites={ui.sites}
            here={ui.sites.some(({ name }) => name === here) ? "" : here}
            onAct={(act, { id, rev, manifest_sha256, step_ids }) => tell({ type: "suggestion", act: { id, rev, act, manifest_sha256, step_ids } })}
            onPause={(act) => tell({ type: "pause", act })}
            onPick={(act) => tell({ type: "pick up", act })}
            onGoal={(title) => tell({ type: "goal", title })}
            onStay={(minutes) => { void tell({ type: "stay", minutes }); }}
            onSite={(name, waits) => { void tell({ type: "site", name, waits }); }}
            onAnother={(address) => tell({ type: "another site", address })}
            onHelp={help}
        />,
        root,
    );
}

pressOnce(document);
listenHere(document);
void follow((stored) => {
    latest = stored;
    draw();
});
void look();
void chrome.tabs.query({ active: true, currentWindow: true }).then(([tab]) => {
    // Of a private window nobody asks to have anything written down.
    here = tab?.url && !tab.incognito ? meant(tab.url) ?? "" : "";
    draw();
});
