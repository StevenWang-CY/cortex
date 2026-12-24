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
    /** A day to look at as long as there is nothing in this one. */
    example: DayView["table"];
    width: number;
    /** What this browser is called. */
    browser: string;
    onOpen: () => void;
    onNewTab: () => void;
}

const RELEASES = "https://github.com/StevenWang-CY/cortex/releases";
const CONNECT = "In the app, under Settings, Browser and editor, connect this browser. Then this page goes on by itself.";

/** What there is to do before Cortex is there. This browser can open the app only if they know each other. */
function Before({ reach, onOpen }: { reach: Exclude<Reach, "connected"> } & Pick<Props, "onOpen">) {
    const app = (words: string) => <a href={RELEASES}>{words}</a>, opens = (words: string) => <button type="button" onClick={onOpen}>{words}</button>;
    switch (reach) {
        case "looking": return <p>The app does the work. This extension lets it see which pages you have open, and open one for you when you say so.</p>;
        case "missing": return <p>The app isn’t running on this Mac. {opens("Open it")}, and this page goes on by itself. No app yet? {app("Get it.")}</p>;
        case "unlinked": return <p>{CONNECT} No app yet? {app("Get it.")}</p>;
        case "refused": return <p>{CONNECT} {opens("Open the app.")}</p>;
        case "outdated": return <p>The app on this Mac and this extension are of different ages. {app("Get the latest")}, and once they fit together this page goes on by itself.</p>;
    }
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
                            <p>It draws itself while you work. A new tab shows it, with what you were doing and where you left off.</p>
                            <div class="bar"><button type="button" class="press main" onClick={onNewTab}>Open a new tab</button></div>
                        </section>
                        <Timetable
                            table={!begun ? example : hidden ? bare(day.table) : day.table}
                            width={width} size="page" margin={width < 700 ? 24 : 56} hours24={begun ? day.hours24 : true} held={begun && still} draw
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
                        <Headline text={reach === "looking" ? "Looking for Cortex." : reach === "outdated" ? "Now get the latest Cortex." : "Now open Cortex."} />
                        <Before reach={reach} onOpen={onOpen} />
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
                        Shows your day. If {browser} asks, keep it; you can switch it off in Cortex, under General.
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
