import type { PickUp } from "../generated/cortex_schemas";

/** Things to carry on with. What this browser can open is a real link, so Command-click works. */
export function PickUpRows({ rows, onPick }: { rows: readonly PickUp[]; onPick: (id: string) => void }) {
    return (
        <ul class="rows">
            {rows.map((row) => {
                const inside = [<strong key="t">{row.title}</strong>, <span key="d">{row.note ?? row.detail}</span>];
                return (
                    <li key={row.id}>
                        {row.href ? (
                            <a class="line" href={row.href} title={row.title}>{inside}</a>
                        ) : row.note ? (
                            <div class="line" title={row.title}>{inside}</div>
                        ) : (
                            <button type="button" class="line" title={row.title} onClick={() => onPick(row.id)}>{inside}</button>
                        )}
                    </li>
                );
            })}
        </ul>
    );
}
