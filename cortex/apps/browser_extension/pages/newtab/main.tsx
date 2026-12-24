import { render } from "preact";
import { pressOnce } from "@shared/ui/once";
import { listenHere } from "@shared/ui/said";
import { browser } from "../../between/browser";
import { tell } from "../../between/messages";
import { standing } from "../../between/standing";
import { help, look } from "../press";
import { follow, hidesWords, type Stored } from "../stored";
import { asOf, untilNextMinute } from "../today";
import { NewTab } from "./page";

const root = document.getElementById("app") ?? document.body;

/** The day whose line has drawn itself. It does so on the first look of a day, and then it is there. */
const DRAWN = "drawn";
const DRAW_MS = 1_000;

let stored: Stored | null = null;
let drawing = false;
let tick = 0;

function draw(): void {
    if (!stored) return;
    const { ui, day } = stored;
    const today = asOf(day, Date.now());
    if (!drawing && !document.hidden && (today.table.strokes ?? []).length > 0 && localStorage.getItem(DRAWN) !== today.day) {
        localStorage.setItem(DRAWN, today.day);
        drawing = true;
        setTimeout(() => { drawing = false; draw(); }, DRAW_MS);
    }
    render(
        <NewTab
            apart={standing(ui)} unknown={ui.link === "unknown"} hidden={hidesWords(stored)} day={today} suggestion={ui.suggestion}
            width={document.documentElement.clientWidth} draw={drawing}
            onPause={(act) => tell({ type: "pause", act })}
            onPick={(act) => tell({ type: "pick up", act })}
            onGoal={(title) => tell({ type: "goal", title })}
            onHelp={help}
        />,
        root,
    );
}

/** Once a minute, and only while somebody can see it, the marker moves on. */
function keepTime(): void {
    clearTimeout(tick);
    if (!document.hidden) tick = window.setTimeout(() => { draw(); keepTime(); }, untilNextMinute(Date.now()));
}

/**
 * The person wants their browser's own page. If it leads back here, which some
 * browsers do, the tab stays empty rather than going round in circles.
 */
async function giveWay(): Promise<void> {
    const LEFT = "left";
    if (Date.now() - Number(sessionStorage.getItem(LEFT) ?? 0) < 3_000) return;
    sessionStorage.setItem(LEFT, String(Date.now()));
    // Without a number Chrome would take the tab in front, and that may be another one.
    const here = await chrome.tabs.getCurrent();
    if (here?.id !== undefined) await chrome.tabs.update(here.id, { url: browser() === "edge" ? "edge://newtab/" : "chrome://new-tab-page/" });
}

pressOnce(document);
listenHere(document);
void follow((next) => {
    if (!next.newTab) {
        void giveWay();
        return;
    }
    stored = next;
    draw();
});
// Also when a scrollbar comes that takes some of the width.
new ResizeObserver(draw).observe(document.documentElement);
document.addEventListener("visibilitychange", () => { draw(); keepTime(); });
keepTime();
void look();
