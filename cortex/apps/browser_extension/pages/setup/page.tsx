import type { ComponentChildren } from "preact";
import { Brand } from "@shared/ui/mark";
import { Timetable } from "@shared/ui/timetable";
import type { DayView } from "../../between/snapshot";
import { Headline } from "../headline";
import { bare } from "../today";

export type Reach =
    | "looking"
    | "missing" // not running, but this browser can start it
    | "unlinked" // it has never introduced itself to this browser
    | "refused" // it is there, and does not take this browser
    | "outdated" // it speaks another version
    | "connected";

interface Props {
    reach: Reach;
    /** Nothing is measured. */
    still: boolean;
    /** The lines of this day may be seen, its words may not. */
    hidden: boolean;
    day: DayView;
    width: number;
    onOpen: () => void;
}

const CONNECT = [
    "Now open Cortex.",
    "In the app, under Settings, Browser and editor, connect this browser. Then this page goes on by itself.",
] as const;
const WORDS: Readonly<Record<Exclude<Reach, "connected">, readonly [title: string, text: string]>> = {
    looking: [
        "Looking for Cortex.",
        "The app does the work. This extension lets it see which pages you have open, and open one for you when you say so.",
    ],
    missing: ["Now open Cortex.", "The app isn’t running on this Mac. Once it is, this page goes on by itself."],
    unlinked: CONNECT,
    refused: CONNECT,
    outdated: [
        "Now get the latest Cortex.",
        "The app on this Mac and this extension are of different ages. Once they fit together, this page goes on by itself.",
    ],
};

/** Where this browser can open it. */
const IN_REACH: ReadonlySet<Reach> = new Set(["missing", "refused"]);

/** Shown once, after the extension is installed: is Cortex there, and what is this for. */
export function Setup({ reach, still, hidden, day, width, onOpen }: Props) {
    return (
        <>
            <header><Brand held={still} /></header>
            <main>
                {reach === "connected" ? (
                    <>
                        <section>
                            <Headline text="This is your day." />
                            <p>It draws itself while you work. A new tab shows it, with what you were doing and where you left off.</p>
                        </section>
                        <Timetable table={hidden ? bare(day.table) : day.table} width={width} size="page" margin={width < 700 ? 24 : 56} held={still} draw />
                    </>
                ) : (
                    <section role="status">
                        <Headline text={WORDS[reach][0]} />
                        <p>{WORDS[reach][1]}</p>
                        {reach !== "looking" && (
                            <div class="bar">
                                {IN_REACH.has(reach) && <button type="button" class="press main" onClick={onOpen}>Open Cortex</button>}
                                <a class={IN_REACH.has(reach) ? "press" : "press main"} href="https://github.com/StevenWang-CY/cortex/releases">Get the app</a>
                            </div>
                        )}
                    </section>
                )}
                <dl>
                    <Point name="Sees">
                        Addresses and titles of your tabs, and how far you are in a video or a course on fourteen learning sites.
                    </Point>
                    <Point name="Changes">
                        Nothing by itself. It opens a tab or brings one forward after you agree, and takes that back when you ask.
                    </Point>
                    <Point name="Sends">
                        To Cortex on this Mac, and nowhere else. Cortex passes on titles and sites if you switch on Claude, and
                        open pages if you link your Macs and choose to.
                    </Point>
                    <Point name="New tab">
                        Shows your day. If Chrome asks, keep it; you can switch it off in Cortex, under General.
                    </Point>
                </dl>
            </main>
        </>
    );
}

function Point({ name, children }: { name: string; children: ComponentChildren }) {
    return (
        <div>
            <dt>{name}</dt>
            <dd>{children}</dd>
        </div>
    );
}
