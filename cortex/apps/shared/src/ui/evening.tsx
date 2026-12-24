import type { DayView, PickUpAct } from "../generated/cortex_schemas";
import { Place } from "./place";
import { usePressed } from "./pressed";
import { PickUpRows } from "./rows";

/**
 * What the day was like, once it is over, and where tomorrow could begin: a row like those to
 * pick up. Once it was pressed, it says that tomorrow begins there.
 */
export function Evening({ told, begin, onBegin }: Pick<DayView, "told" | "begin"> & {
    onBegin: (act: Omit<PickUpAct, "request_id">) => void;
}) {
    const [waiting, press] = usePressed(begin);
    const facts = told ?? [];
    if (facts.length === 0 && !begin) return null;
    const choose = (id: string): void => {
        if (waiting) return;
        press();
        onBegin({ ids: [id], tomorrow: true });
    };
    return (
        <section class="evening" aria-label="What the day was like">
            {facts.map((fact) => <p key={fact} class="under">{fact}</p>)}
            {begin && <Place><PickUpRows rows={[begin]} onPick={choose} /></Place>}
        </section>
    );
}
