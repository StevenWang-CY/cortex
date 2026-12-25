import { useEffect, useState } from "preact/hooks";
import type { DayView, PauseAct, SuggestionView } from "@shared/generated/cortex_schemas";
import { Evening } from "@shared/ui/evening";
import { Goal, SetAGoal, useGoal } from "@shared/ui/goal";
import { PauseControl, QuietLine } from "@shared/ui/pause";
import { Phrases } from "@shared/ui/phrases";
import { PickUps } from "@shared/ui/rows";
import { type Act, Slip, useSlip } from "@shared/ui/slip";
import { Timetable } from "@shared/ui/timetable";
import { isPaused } from "@shared/wire/front";
import { APART } from "../apart";
import type { Snapshot } from "../snapshot";
import type { Press } from "./between";

/** Space at both sides of the words. The day's lines run on to the edge. */
export const MARGIN = 20;

interface Props {
    readonly snapshot: Snapshot;
    readonly width: number;
    readonly onPress: (press: Press) => void;
}

export function Page({ snapshot, width, onPress }: Props) {
    const { standing, day, suggestion } = snapshot;
    if (standing === "looking") return null;
    return day ? <Today day={day} suggestion={suggestion} width={width} onPress={onPress} /> : <Away standing={standing} onPress={onPress} />;
}

/**
 * The day beside the code, or the suggestion while there is one. It stands there
 * for hours, so nothing in it moves. While others look at the screen, Cortex sends
 * a day with nothing private in it, and the suggestion is not for them.
 */
function Today({ day, suggestion: latest, width, onPress }: { day: DayView; suggestion: SuggestionView | null } & Pick<Props, "width" | "onPress">) {
    const held = isPaused(day), takesGoal = !held && !day.hide_words;
    /** Nobody says here whether it was heard. The next picture shows it, or does not. */
    const tell = (press: Press): undefined => { onPress(press); };
    const pause = (act: PauseAct): undefined => tell({ type: "pause", act });
    const [asking, ask] = useState<"goal" | "pause" | null>(null);
    // A question that somebody has left open does not come back by itself after a pause.
    useEffect(() => { ask(null); }, [held, takesGoal]);
    const writing = asking === "goal" && takesGoal;
    const goal = useGoal(day, writing, (open) => ask(open ? "goal" : null), (title) => tell({ type: "goal", title }));
    const suggestion = useSlip(latest, !day.hide_words && !writing, (act, view) => tell(pressed(view, act)));
    // This editor cannot open a page by itself, so every row is asked of Cortex.
    const rows = (day.pick_up ?? []).map((row) => ({ ...row, href: null }));
    return (
        <main>
            {suggestion ? (
                <>
                    <h1 class="unseen">Cortex suggests</h1>
                    <Slip key={suggestion.card.view.id} {...suggestion} />
                </>
            ) : (
                <>
                    <section>
                        {takesGoal && goal.stands ? <Goal {...goal} /> : <h1 class="title"><Phrases text={day.title} /></h1>}
                        {!writing && day.detail && <p class="under">{day.detail}</p>}
                    </section>
                    {!writing && (
                        <>
                            <Timetable table={day.table} width={width} size="popup" margin={MARGIN} hours24={day.hours24} held={held} />
                            <Evening told={day.told} begin={day.begin} onBegin={(act) => tell({ type: "pick up", act })} />
                            <PickUps
                                rows={rows} latest={latest && [latest.id, latest.rev]}
                                onPick={(ids) => tell({ type: "pick up", act: { ids: ids as Picked } })}
                            />
                        </>
                    )}
                </>
            )}
            {!writing && (
                <footer class="bar foot">
                    {!suggestion && <QuietLine quieted={day.quieted} onPause={pause} />}
                    <PauseControl
                        quieted={day.quieted} main={!suggestion} open={asking === "pause"} onOpen={(open) => ask(open ? "pause" : null)}
                        onPause={pause}
                    />
                    {takesGoal && !goal.stands && !suggestion && asking === null && <SetAGoal {...goal} />}
                    {asking !== "pause" && <button type="button" class="press far" onClick={() => onPress({ type: "app" })}>Open Cortex</button>}
                </footer>
            )}
        </main>
    );
}

/** As many as the document says at the most. */
type Picked = Extract<Press, { type: "pick up" }>["act"]["ids"];

/** Exactly what was on the screen when it was pressed. */
function pressed({ id, rev, manifest_sha256 = null, step_ids = [] }: SuggestionView, act: Act): Press {
    return { type: "suggestion", rev, act: { id, act, manifest_sha256, step_ids } };
}

function Away({ standing, onPress }: { standing: Exclude<Snapshot["standing"], "looking">; onPress: Props["onPress"] }) {
    const { title, text, button } = APART[standing];
    return (
        <main>
            <section role="status">
                <h1 class="title">{title}</h1>
                <p class="under">{text}</p>
            </section>
            {button && (
                <footer class="bar foot">
                    <button type="button" class="press main" onClick={() => onPress({ type: "app" })}>{button}</button>
                </footer>
            )}
        </main>
    );
}
