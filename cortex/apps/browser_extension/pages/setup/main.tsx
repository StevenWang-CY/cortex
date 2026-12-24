import { render } from "preact";
import { pressOnce } from "@shared/ui/once";
import { browser } from "../../between/browser";
import { tell } from "../../between/messages";
import type { Link } from "../../between/snapshot";
import { isStill } from "../../between/standing";
import { look } from "../press";
import { follow, hidesWords, type Stored } from "../stored";
import { asOf } from "../today";
import { exampleDay } from "./example";
import { type Reach, Setup } from "./page";

const root = document.getElementById("app") ?? document.body;
const LOOK_MS = 3_000;

const REACHES: Readonly<Record<Link, Reach>> = {
    unknown: "looking", starting: "looking", stopping: "missing", down: "missing",
    unlinked: "unlinked", refused: "refused", outdated: "outdated", up: "connected",
};

/** Whoever is setting this up has just opened the app, or is about to. */
const looking = setInterval(() => { if (!document.hidden) void look(); }, LOOK_MS);
let latest: Stored | null = null;

function draw(): void {
    if (!latest) return;
    const { ui, day } = latest, reach = REACHES[ui.link];
    if (reach === "connected") clearInterval(looking);
    render(
        <Setup
            reach={reach} still={isStill(ui, day)} hidden={hidesWords(latest)} day={asOf(day, Date.now())} example={exampleDay(Date.now())}
            width={document.documentElement.clientWidth} browser={browser() === "edge" ? "Edge" : "Chrome"}
            onOpen={() => { void tell({ type: "open" }); }}
            onNewTab={() => { void chrome.tabs.create({}); }}
        />,
        root,
    );
}

pressOnce(document);
void follow((stored) => {
    latest = stored;
    draw();
});
new ResizeObserver(draw).observe(document.documentElement);
void look();
