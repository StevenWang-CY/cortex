import { useRef } from "preact/hooks";
import type { DayView, PickUp } from "../generated/cortex_schemas";
import { NO_ANSWER } from "./card";
import { type Told, usePressed } from "./pressed";
import { tip } from "./tip";
import { Trouble } from "./trouble";

/** Lines with a place at the left, and at the right what a press does. What this browser can open is a real link, so Command-click works. `kind` is a class of theirs. */
export function PickUpRows({ rows, onPick, kind = "" }: { rows: readonly PickUp[]; onPick: (id: string) => void; kind?: string }) {
    return (
        <ul class={`rows ${kind}`.trim()}>
            {rows.map((row) => {
                const inside = [<strong key="t">{row.title}</strong>, <span key="d">{row.note ?? row.detail}</span>];
                return (
                    <li key={row.id}>
                        {row.href ? (
                            <a class="line" href={row.href} onPointerEnter={({ currentTarget }) => tip(currentTarget, row.href ?? "")}>{inside}</a>
                        ) : row.note ? (
                            <div class="line noted" onPointerEnter={({ currentTarget }) => tip(currentTarget)}>{inside}</div>
                        ) : (
                            <button type="button" class="line" onPointerEnter={({ currentTarget }) => tip(currentTarget)} onClick={() => onPick(row.id)}>{inside}</button>
                        )}
                    </li>
                );
            })}
        </ul>
    );
}

interface Props {
    readonly rows: readonly PickUp[];
    /** The Mac they are all from, if all of them can be opened at once. */
    readonly from?: DayView["continue_from"];
    /** The latest word of Cortex about a suggestion. What comes of a press is one, so another word is the answer. */
    readonly latest: unknown;
    readonly onPick: (ids: readonly string[]) => Told;
}

/** Things to carry on with. Cortex opens them, but for those that this browser can open by itself. */
export function PickUps({ rows, from, latest, onPick }: Props) {
    const { waiting, lost, press } = usePressed(latest);
    /** Until somebody has answered, the same thing asked for again would be there twice. */
    const asked = useRef<readonly string[]>([]);
    const pick = (ids: readonly string[]) => {
        const anew = waiting ? ids.filter((id) => !asked.current.includes(id)) : ids;
        if (anew.length === 0) return;
        asked.current = waiting ? [...asked.current, ...anew] : anew;
        press(onPick(anew));
    };
    if (rows.length === 0) return null;
    return (
        <>
            <div class="over">
                <h2 class="aside">Pick up</h2>
                {from && rows.length > 1 && (
                    <button type="button" class="press" aria-description={`From ${from}`} onClick={() => pick(rows.map(({ id }) => id))}>Continue here</button>
                )}
            </div>
            <PickUpRows rows={rows} onPick={(id) => pick([id])} />
            <Trouble words={lost ? NO_ANSWER : ""} />
        </>
    );
}
