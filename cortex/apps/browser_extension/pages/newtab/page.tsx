import type { PauseAct } from "@shared/generated/cortex_schemas";
import { Evening } from "@shared/ui/evening";
import { Brand } from "@shared/ui/mark";
import { PauseControl } from "@shared/ui/pause";
import { PickUpRows } from "@shared/ui/rows";
import { Timetable } from "@shared/ui/timetable";
import { isPaused } from "@shared/wire/front";
import type { Picked } from "../../between/messages";
import type { DayView } from "../../between/snapshot";
import type { Help, Standing } from "../../between/standing";
import { useAsking } from "../asking";
import { Headline } from "../headline";
import { bare } from "../today";

interface Props {
    /** Cortex is not there. Then this is the day as it last knew it. */
    apart: Standing | null;
    /** Nobody knows yet whether it is there. Until then there is nothing to press. */
    unknown: boolean;
    /** The lines of this day may be seen, its words may not. */
    hidden: boolean;
    day: DayView;
    width: number;
    draw: boolean;
    onPause: (act: PauseAct) => void;
    onPick: (act: Picked) => void;
    onHelp: (does: Help) => void;
}

/**
 * Hands the thread back, then gets out of the way: what you were doing, how the
 * day went so far, and what there is to carry on with. Nothing moves once the
 * page is there, nothing asks for anything, and the address bar keeps the cursor.
 */
export function NewTab({ apart, unknown, hidden, day, width, draw, onPause, onPick, onHelp }: Props) {
    const margin = width < 700 ? 24 : 56;
    const held = !apart && isPaused(day);
    const [asking, ask] = useAsking<"pause">([!apart, held].join());
    // Without Cortex, only what this browser can open by itself.
    const rows = hidden ? [] : (day.pick_up ?? []).filter((row) => !apart || row.href);
    /** Six of them at most, as the document says. */
    const all = rows.map((row) => row.id) as Picked["ids"];
    // And where tomorrow begins, only if that is settled.
    const begin = !apart || day.begin?.note != null ? day.begin : null;
    const week = hidden ? [] : day.week ?? [];
    const [title, detail] = words(day, apart, hidden);
    const button = apart?.button;
    return (
        <>
            <header>
                <Brand held={held || !!apart} />
                {!apart && !unknown && <PauseControl quieted={day.quieted} open={asking !== null} onOpen={(open) => { ask(open ? "pause" : null); }} onPause={onPause} />}
                {button && <button type="button" class="press" onClick={() => { onHelp(button.does); }}>{button.label}</button>}
            </header>
            <main>
                <section class="now">
                    {title ? <Headline text={title} /> : <h1 class="unseen">Your day</h1>}
                    {detail && <p>{detail}</p>}
                </section>
                <Timetable table={hidden ? bare(day.table) : day.table} width={width} size="page" margin={margin} held={held} draw={draw} />
                <div class="foot">
                    <div>
                        {!hidden && <Evening told={day.told} begin={begin} onBegin={onPick} />}
                        {rows.length > 0 && (
                            <section>
                                <div class="over">
                                    <h2 class="aside">Pick up</h2>
                                    {!apart && day.continue_from && rows.length > 1 && (
                                        <button type="button" class="press" onClick={() => { onPick({ ids: all }); }}>Continue from {day.continue_from}</button>
                                    )}
                                </div>
                                <PickUpRows rows={rows} onPick={(id) => { onPick({ ids: [id] }); }} />
                            </section>
                        )}
                    </div>
                    {week.length > 1 && (
                        <section>
                            <h2 class="aside">This week</h2>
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

/** The headline and the line under it. */
function words(day: DayView, apart: Standing | null, hidden: boolean): readonly [title: string, detail: string] {
    if (apart) return hidden || !day.title_is_goal ? [apart.title, apart.text] : [day.title, `${apart.title} ${apart.text}`];
    if (hidden) return ["", ""];
    return [day.title, day.quieted?.kind === "quiet" ? `${day.quieted.title}.` : day.detail ?? ""];
}
