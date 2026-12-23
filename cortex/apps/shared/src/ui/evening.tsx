import type { DayView, PickUpAct } from "../generated/cortex_schemas";
import { Phrases } from "./phrases";
import { Place } from "./place";
import { usePressed } from "./pressed";

/**
 * What the day was like, once it is over, and where tomorrow could begin. When that
 * is settled, a sentence says so in the place of the button.
 */
export function Evening({ told, begin, onBegin }: Pick<DayView, "told" | "begin"> & {
    onBegin: (act: Omit<PickUpAct, "request_id">) => void;
}) {
    const [waiting, press] = usePressed(begin);
    const facts = told ?? [];
    if (facts.length === 0 && !begin) return null;
    const choose = (id: string) => () => {
        press();
        onBegin({ ids: [id], tomorrow: true });
    };
    return (
        <section class="evening" aria-label="What the day was like">
            {facts.map((fact) => <p key={fact} class="under">{fact}</p>)}
            {begin && (
                <Place>
                    {begin.note == null
                        ? <button type="button" class="press" disabled={waiting} onClick={choose(begin.id)}><span><Phrases text={begin.title} /></span></button>
                        : <p class="begun" role="status"><span><Phrases text={begin.note} /></span></p>}
                </Place>
            )}
        </section>
    );
}
