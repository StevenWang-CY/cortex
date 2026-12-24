import type { PauseAct } from "@shared/generated/cortex_schemas";
import { Evening } from "@shared/ui/evening";
import { Goal, QUESTION, SetAGoal, useGoal } from "@shared/ui/goal";
import { Brand } from "@shared/ui/mark";
import { PauseControl, QuietLine } from "@shared/ui/pause";
import type { Told } from "@shared/ui/pressed";
import { PickUps } from "@shared/ui/rows";
import { Timetable } from "@shared/ui/timetable";
import { isPaused } from "@shared/wire/front";
import type { Picked } from "../../between/messages";
import type { DayView, SuggestionView } from "../../between/snapshot";
import type { Help, Standing } from "../../between/standing";
import { useAsking } from "../asking";
import { Day } from "../day";
import { Headline, lookOf } from "../headline";

interface Props {
    /** Cortex is not there. Then this is the day as it last knew it. */
    apart: Standing | null;
    /** Nobody knows yet whether it is there. Until then there is nothing to press. */
    unknown: boolean;
    /** The lines of this day may be seen, its words may not. */
    hidden: boolean;
    day: DayView;
    /** It is not drawn here, but it is what comes of a press on something to carry on with. */
    suggestion: SuggestionView | null;
    /** "Eleven sites wait until 16:20.", as long as somebody stays on something. */
    staying: string;
    width: number;
    draw: boolean;
    onPause: (act: PauseAct) => Told;
    onPick: (act: Picked) => Told;
    onGoal: (title: string) => Told;
    /** Let the sites through that wait. */
    onLeave: () => void;
    onHelp: (does: Help) => void;
}

/**
 * Hands the thread back, then gets out of the way: what you were doing, how the
 * day went so far, and what there is to carry on with. Nothing moves once the
 * page is there, nothing asks for anything, and the address bar keeps the cursor.
 */
export function NewTab({ apart, unknown, hidden, day, suggestion, staying, width, draw, onPause, onPick, onGoal, onLeave, onHelp }: Props) {
    const held = !apart && isPaused(day), shared = day.hide_words === true;
    const [asking, ask] = useAsking<"pause" | "goal">([!apart, held, shared].join());
    const takesGoal = !apart && !hidden && !held && !shared;
    const goal = useGoal(day, asking === "goal" && takesGoal, (open) => { ask(open ? "goal" : null); }, onGoal);
    // Without Cortex, only what this browser can open by itself.
    const rows = hidden ? [] : (day.pick_up ?? []).filter((row) => !apart || row.href);
    // And where tomorrow begins, only if that is settled.
    const begin = !apart || day.begin?.note != null ? day.begin : null;
    const week = hidden ? [] : day.week ?? [];
    const aboutAGoal = takesGoal && goal.stands;
    const [title, detail] = aboutAGoal ? ["", goal.open ? "" : day.detail] : words(day, apart, hidden);
    const button = apart?.button;
    const pause = !apart && !unknown && (
        <PauseControl main quieted={day.quieted} open={asking === "pause"} onOpen={(open) => { ask(open ? "pause" : null); }} onPause={onPause} />
    );
    // In a pause there is one thing to press, and it stands under the sentence that says until when.
    const waits = held && day.quieted?.kind === "pause";
    return (
        <>
            <header>
                <Brand held={held || !!apart} />
                {staying !== "" && asking === null && (
                    <p class="bar quiet">
                        <span>{staying}</span>
                        <button type="button" class="press" onClick={onLeave}>Let them through</button>
                    </p>
                )}
                {!apart && !unknown && asking === null && <QuietLine quieted={day.quieted} onPause={onPause} />}
                {takesGoal && !aboutAGoal && !unknown && asking === null && <SetAGoal {...goal} />}
                {!waits && pause}
            </header>
            <main>
                <section class="now">
                    {aboutAGoal ? <Goal {...goal} look={lookOf(goal.goal || QUESTION)} /> : title ? <Headline text={title} /> : <h1 class="unseen">Your day</h1>}
                    {detail && <p>{detail}</p>}
                    {button && <div class="bar"><button type="button" class="press main" onClick={() => { onHelp(button.does); }}>{button.label}</button></div>}
                    {waits && <div class="bar">{pause}</div>}
                </section>
                {/* Nobody can say where the day stands now while Cortex is not there. And while somebody writes, the highlighter is on their words. */}
                <Day table={apart || goal.open ? { ...day.table, now: null } : day.table} hidden={hidden} width={width} hours24={day.hours24} held={held} draw={draw} />
                <div class="below">
                    <div>
                        {!hidden && <Evening told={day.told} begin={begin} onBegin={onPick} />}
                        {rows.length > 0 && (
                            <section>
                                <PickUps
                                    rows={rows} from={apart ? null : day.continue_from} latest={suggestion && [suggestion.id, suggestion.rev]}
                                    onPick={(ids) => onPick({ ids: ids as Picked["ids"] })}
                                />
                            </section>
                        )}
                    </div>
                    {week.length > 1 && (
                        <section>
                            <h2 class="aside">Days</h2>
                            <ol class="week">
                                {week.map((past) => (
                                    <li key={past.date}>
                                        <Timetable table={past.table} width={112} size="small" />
                                        <p>{past.label}</p>
                                        <p class="total">{past.total}</p>
                                    </li>
                                ))}
                            </ol>
                        </section>
                    )}
                </div>
            </main>
        </>
    );
}

/** The headline and the line under it, where nobody can set a goal. */
function words(day: DayView, apart: Standing | null, hidden: boolean): readonly [title: string, detail: string] {
    if (apart) return hidden || !day.title_is_goal ? [apart.title, apart.text] : [day.title, `${apart.title} ${apart.text}`];
    return hidden ? ["", ""] : [day.title, day.detail ?? ""];
}
