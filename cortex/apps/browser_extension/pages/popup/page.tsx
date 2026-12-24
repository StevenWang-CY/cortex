import { useState } from "preact/hooks";
import type { PauseAct } from "@shared/generated/cortex_schemas";
import { Ask } from "@shared/ui/ask";
import { Evening } from "@shared/ui/evening";
import { Goal, SetAGoal, useGoal } from "@shared/ui/goal";
import { Brand } from "@shared/ui/mark";
import { PauseControl, QuietLine } from "@shared/ui/pause";
import { Place } from "@shared/ui/place";
import type { Told } from "@shared/ui/pressed";
import { PickUps } from "@shared/ui/rows";
import { type Act, Slip, useSlip } from "@shared/ui/slip";
import { Timetable } from "@shared/ui/timetable";
import { isPaused } from "@shared/wire/front";
import type { Picked } from "../../between/messages";
import type { DayView, Site, SuggestionView } from "../../between/snapshot";
import type { Help, Standing } from "../../between/standing";
import { useAsking } from "../asking";
import { bare } from "../today";
import { Sites } from "./sites";

export const POPUP_WIDTH = 360;

export interface Does {
    /** What was on the screen when it was pressed is what the person agrees to. */
    onAct: (act: Act, view: SuggestionView) => Told;
    onPause: (act: PauseAct) => Told;
    onPick: (act: Picked) => Told;
    onGoal: (title: string) => Told;
    /** Minutes to be kept from distracting sites, 0 until told otherwise, null to let go. */
    onStay: (minutes: number | null) => void;
    /** Always let this site through, or let it wait again. */
    onSite: (name: string, waits: boolean) => void;
    /** Let one more site wait. False if nobody can tell which one is meant. */
    onAnother: (address: string) => Promise<boolean>;
    onHelp: (does: Help) => void;
}

interface Props extends Does {
    /** Cortex is not there to speak for itself. */
    apart: Standing | null;
    /** Nobody knows yet whether it is there. Until then there is nothing to press. */
    unknown: boolean;
    /** The line of this day may be seen, its words may not. */
    hidden: boolean;
    day: DayView;
    suggestion: SuggestionView | null;
    /** The distracting sites wait at this moment. */
    staying: boolean;
    /** "Eleven sites wait until 16:20." */
    waiting: string;
    sites: readonly Site[];
    /** The site of the tab on which this was opened, or nothing if it is one of these, or none at all. */
    here: string;
}

const STAY: readonly (readonly [text: string, minutes: number])[] = [
    ["25 min", 25],
    ["50 min", 50],
    ["Until I say", 0],
];

/** What Cortex is doing, and how to stop it. */
export function Popup({ apart, unknown, hidden, day, suggestion: latest, staying, waiting, sites, here, ...does }: Props) {
    const quieted = apart ? null : day.quieted;
    const held = !apart && isPaused(day);
    /** Others may see the screen. This day says so in the place of the goal, and has nothing private in it. */
    const shared = day.hide_words === true;
    const [asking, ask] = useAsking<"goal" | "pause" | "stay">([!apart, held, shared].join());
    const [listing, setListing] = useState(false);
    const takesGoal = !apart && !hidden && !held && !shared;
    // Whoever writes the goal, or looks through the sites, is thinking about that. Nothing else is there meanwhile.
    const writing = asking === "goal" && takesGoal;
    const goal = useGoal(day, writing, (open) => { ask(open ? "goal" : null); }, does.onGoal);
    const suggestion = useSlip(latest, !apart && !hidden && !shared && !writing, does.onAct);
    const told = !apart && !hidden && !suggestion;
    const rows = told ? (day.pick_up ?? []).slice(0, 2) : [];
    const choosing = asking === "stay" && !apart && !held && !staying;
    const wait = !writing && (staying || choosing);
    const listed = listing && wait;
    const which = wait && (
        <Sites waiting={waiting} sites={sites} here={here} open={listed} onOpen={setListing} onSite={does.onSite} onAnother={does.onAnother} />
    );
    const hold = staying ? (
        <button type="button" class="press far" onClick={() => { does.onStay(null); }}>Let them through</button>
    ) : (choosing || (day.title_is_goal && takesGoal && !suggestion)) && (
        <Ask
            label="Stay on this" question="Stay on this for how long" answers={STAY} far
            open={choosing} onOpen={(open) => { ask(open ? "stay" : null); }} onAnswer={does.onStay}
        />
    );
    const under = apart ? apart.text : hidden || wait ? "" : day.detail;
    return (
        <main>
            <header>
                <Brand held={held || !!apart} />
                {!apart && !unknown && <button type="button" class="press" onClick={() => { does.onHelp("open"); }}>Open Cortex</button>}
            </header>
            {suggestion ? (
                <>
                    <h1 class="unseen">Cortex suggests</h1>
                    <Slip key={suggestion.card.view.id} {...suggestion} />
                    {which && <section>{which}</section>}
                </>
            ) : (
                <section role={apart ? "status" : undefined}>
                    {takesGoal && goal.stands ? (
                        <Goal {...goal} />
                    ) : hidden && !apart ? (
                        <h1 class="unseen">Your day</h1>
                    ) : (
                        <h1 class="title">{apart ? apart.title : day.title}</h1>
                    )}
                    {under && !writing && <p class="under">{under}</p>}
                    {which}
                </section>
            )}
            {!writing && !listed && (
                <>
                    {!apart && !suggestion && (
                        <Timetable table={hidden ? bare(day.table) : day.table} width={POPUP_WIDTH} size="popup" margin={20} hours24={day.hours24} held={held} />
                    )}
                    {told && <Evening told={day.told} begin={day.begin} onBegin={does.onPick} />}
                    <PickUps rows={rows} latest={latest && [latest.id, latest.rev]} onPick={(ids) => does.onPick({ ids: ids as Picked["ids"] })} />
                    {!unknown && (
                        <footer class="bar foot">
                            {!apart && !suggestion && <QuietLine quieted={quieted} onPause={does.onPause} />}
                            {apart?.button && <Helping button={apart.button} onHelp={does.onHelp} />}
                            {!apart && !choosing && (
                                <PauseControl
                                    quieted={quieted} main={!suggestion} onPause={does.onPause}
                                    open={asking === "pause"} onOpen={(open) => { ask(open ? "pause" : null); }}
                                />
                            )}
                            {takesGoal && !goal.stands && !suggestion && asking === null && <SetAGoal {...goal} />}
                            {asking !== "pause" && hold && <Place>{hold}</Place>}
                            {held && <button type="button" class="press far" onClick={() => { does.onHelp("stop"); }}>Quit Cortex</button>}
                        </footer>
                    )}
                </>
            )}
        </main>
    );
}

function Helping({ button: { does, label }, onHelp }: { button: NonNullable<Standing["button"]> } & Pick<Does, "onHelp">) {
    return <button type="button" class="press main" onClick={() => { onHelp(does); }}>{label}</button>;
}
