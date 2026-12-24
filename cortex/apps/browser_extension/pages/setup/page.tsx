import type { ComponentChildren } from "preact";
import { Brand } from "@shared/ui/mark";
import { reasonsOf } from "@shared/ui/reasons";
import type { DayView } from "../../between/snapshot";
import { Day } from "../day";
import { Headline } from "../headline";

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
    /** A day to look at as long as there is nothing in this one. */
    example: DayView["table"];
    width: number;
    /** What this browser is called. */
    browser: string;
    onOpen: () => void;
    onNewTab: () => void;
}

const RELEASES = "https://github.com/StevenWang-CY/cortex/releases";

interface Before {
    readonly title: string;
    readonly text: string;
    /** The steps of the way there are shown: this browser cannot open the app before they know each other. */
    readonly steps?: true;
    /** What this browser can do, and what somebody has to get. */
    readonly opens?: string;
    readonly gets?: string;
}

/** What there is to do before Cortex is there. */
const BEFORE: Readonly<Record<Exclude<Reach, "connected">, Before>> = {
    looking: {
        title: "Looking for Cortex.",
        text: "The app does the work. This extension lets it see which pages you have open, and open one for you when you say so.",
    },
    missing: {
        title: "Now open Cortex.",
        text: "The app isn’t running on this Mac. Once it is, this page goes on by itself.",
        opens: "Open Cortex", gets: "Get the app",
    },
    unlinked: {
        title: "Connect this browser.",
        text: "It takes a minute, in the app. Then this page goes on by itself.",
        steps: true, gets: "Get the app",
    },
    refused: {
        title: "Connect this browser again.",
        text: "Cortex didn’t let it in. Once it does, this page goes on by itself.",
        steps: true, opens: "Open Cortex",
    },
    outdated: {
        title: "Get the latest Cortex.",
        text: "The app and this extension don’t fit together. Once they do, this page goes on by itself.",
        gets: "Get the latest",
    },
};

function Waiting({ reach, browser, onOpen }: { reach: Exclude<Reach, "connected"> } & Pick<Props, "browser" | "onOpen">) {
    const { title, text, steps, opens, gets } = BEFORE[reach];
    return (
        <>
            <Headline text={title} />
            <p>{text}</p>
            {steps && (
                <ol class="stops">
                    <li><strong>Open Cortex</strong><span>in your Applications folder</span></li>
                    <li><strong>Go to Settings, Browser and editor</strong><span>Command-Comma</span></li>
                    <li><strong>Press “Connect” beside {browser}</strong></li>
                </ol>
            )}
            {(opens ?? gets) && (
                <div class="bar">
                    {opens && <button type="button" class="press main" onClick={onOpen}>{opens}</button>}
                    {gets && <a class={opens || steps ? "press" : "press main"} href={RELEASES}>{gets}</a>}
                </div>
            )}
        </>
    );
}

/** Shown once, after the extension is installed: is Cortex there, and what is this for. */
export function Setup({ reach, still, hidden, day, example, width, browser, onOpen, onNewTab }: Props) {
    const begun = (day.table.strokes ?? []).length > 0;
    return (
        <>
            <header><Brand held={still} /></header>
            <main>
                {reach === "connected" ? (
                    <>
                        <section>
                            <Headline text={begun ? "This is your day." : "Your day will be a line."} />
                            <p>
                                It draws itself while you work. A new tab shows it, with what you were doing and where you left off. And under the mark in
                                the toolbar, “Stay on this” has YouTube and sites like it wait while you work on something.
                            </p>
                            <div class="bar"><button type="button" class="press main" onClick={onNewTab}>Open a new tab</button></div>
                        </section>
                        <Day
                            table={begun ? day.table : example} hidden={begun && hidden}
                            width={width} hours24={begun ? day.hours24 : true} held={begun && still} reasons={reasonsOf} draw
                        />
                        {!begun && (
                            <p class="under example">
                                An example. One line for each Mac, one stroke for you: heavier where you stayed with one thing, underlined where it was
                                hard going. A ring is a moment when Cortex spoke.
                            </p>
                        )}
                    </>
                ) : (
                    <section role="status">
                        <Waiting reach={reach} browser={browser} onOpen={onOpen} />
                    </section>
                )}
                <dl>
                    <Point name="Sees">Titles and addresses of your tabs. On fourteen learning sites also how far you are, and on LeetCode whether an attempt failed.</Point>
                    <Point name="Changes">Nothing by itself. It opens a tab when you agree, and closes it when you take that back.</Point>
                    <Point name="Sends">To Cortex on this Mac, and nowhere else. What Cortex passes on, you decide there.</Point>
                    <Point name="New tab">Shows your day. If {browser} asks, keep it. You can switch it off in Cortex, under General.</Point>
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
