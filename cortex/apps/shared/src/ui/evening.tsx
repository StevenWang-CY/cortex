import type { DayView, PickUpAct } from "../generated/cortex_schemas";
import { NO_ANSWER } from "./card";
import { Place } from "./place";
import { type Told, usePressed } from "./pressed";
import { PickUpRows } from "./rows";
import { Trouble } from "./trouble";

/**
 * What the day was like, once it is over, and where tomorrow could begin: a row like those to
 * pick up, with a stop before it. Once it was pressed the stop is filled, and it says that
 * tomorrow begins there.
 */
export function Evening({ told, begin, onBegin }: Pick<DayView, "told" | "begin"> & {
    onBegin: (act: Omit<PickUpAct, "request_id">) => Told;
}) {
    const { waiting, lost, press } = usePressed(begin);
    const facts = told ?? [];
    if (facts.length === 0 && !begin) return null;
    return (
        <section class="evening" aria-label="What the day was like">
            {facts.map((fact) => <p key={fact} class="under">{fact}</p>)}
            {begin && <Place><PickUpRows kind="begin" rows={[begin]} onPick={(id) => { if (!waiting) press(onBegin({ ids: [id], tomorrow: true })); }} /></Place>}
            <Trouble words={lost ? `${NO_ANSWER} Tomorrow does not begin there yet.` : ""} />
        </section>
    );
}
