import { useEffect, useState } from "preact/hooks";
import type { DayView, SuggestionView } from "@shared/generated/cortex_schemas";
import { Evening } from "@shared/ui/evening";
import { PauseControl } from "@shared/ui/pause";
import { Phrases } from "@shared/ui/phrases";
import { PickUpRows } from "@shared/ui/rows";
import { type Act, Slip } from "@shared/ui/slip";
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

/**
 * The day beside the code, or the suggestion while there is one. It stands there
 * for hours, so nothing in it moves. While others look at the screen, Cortex sends
 * a day with nothing private in it, and the suggestion is not for them.
 */
export function Page({ snapshot, width, onPress }: Props) {
    const { standing, day } = snapshot;
    if (standing === "looking") return null;
    if (!day) return <Away standing={standing} onPress={onPress} />;

    const held = isPaused(day);
    const suggestion = day.hide_words ? null : snapshot.suggestion;
    // This editor cannot open a page by itself, so every row is asked of Cortex.
    const rows = (day.pick_up ?? []).map((row) => ({ ...row, href: null }));
    return (
        <main>
            {suggestion ? (
                <>
                    <h1 class="unseen">Cortex suggests</h1>
                    <Slip key={suggestion.id} view={suggestion} onAct={(act) => onPress(pressed(suggestion, act))} />
                </>
            ) : (
                <>
                    <section>
                        <h1 class="title"><Phrases text={day.title} /></h1>
                        <p class="under">{day.detail}</p>
                    </section>
                    <Timetable table={day.table} width={width} size="popup" margin={MARGIN} held={held} />
                    <Evening told={day.told} begin={day.begin} onBegin={(act) => onPress({ type: "pick up", act })} />
                    {rows.length > 0 && <PickUpRows rows={rows} onPick={(id) => onPress({ type: "pick up", act: { ids: [id] } })} />}
                </>
            )}
            <Foot quieted={day.quieted} held={held} main={!suggestion} onPress={onPress} />
        </main>
    );
}

interface FootProps extends Pick<Props, "onPress">, Pick<DayView, "quieted"> {
    readonly held: boolean;
    readonly main: boolean;
}

/** Pause, and the way to the app. */
function Foot({ quieted, held, main, onPress }: FootProps) {
    const [asking, setAsking] = useState(false);
    // A question that somebody has left open does not come back by itself after a pause.
    useEffect(() => { setAsking(false); }, [held]);
    return (
        <footer class="bar">
            <PauseControl
                quieted={quieted} main={main} open={asking} onOpen={setAsking}
                onPause={(act) => onPress({ type: "pause", act })}
            />
            {!asking && <button type="button" class="press far" onClick={() => onPress({ type: "app" })}>Open Cortex</button>}
        </footer>
    );
}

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
                <footer class="bar">
                    <button type="button" class="press main" onClick={() => onPress({ type: "app" })}>{button}</button>
                </footer>
            )}
        </main>
    );
}
