import { render } from "preact";
import { pressOnce } from "@shared/ui/once";
import { listenHere } from "@shared/ui/said";
import { tell } from "../../between/messages";
import { standing } from "../../between/standing";
import { help, look } from "../press";
import { follow, hidesWords, type Stored } from "../stored";
import { asOf, hasSomethingToStayOn } from "../today";
import { Popup } from "./page";

const root = document.getElementById("app") ?? document.body;

function draw(stored: Stored): void {
    const { ui, day } = stored, now = Date.now(), today = asOf(day, now);
    render(
        <Popup
            apart={standing(ui)} unknown={ui.link === "unknown"} hidden={hidesWords(stored)} day={today} suggestion={ui.suggestion}
            staying={ui.stay !== null && ui.link !== "unknown"} couldStay={hasSomethingToStayOn(today, now)} waiting={ui.waiting} sites={ui.sites}
            onAct={(act, { id, rev, manifest_sha256, step_ids }) => tell({ type: "suggestion", act: { id, rev, act, manifest_sha256, step_ids } })}
            onPause={(act) => tell({ type: "pause", act })}
            onPick={(act) => tell({ type: "pick up", act })}
            onGoal={(title) => tell({ type: "goal", title })}
            onStay={(minutes) => { void tell({ type: "stay", minutes }); }}
            onSite={(name, waits) => { void tell({ type: "site", name, waits }); }}
            onHelp={help}
        />,
        root,
    );
}

pressOnce(document);
listenHere(document);
void follow(draw);
void look();
