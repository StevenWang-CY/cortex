import type { DayView } from "@shared/generated/cortex_schemas";

/** Whether hours are written up to 24, as Cortex writes them on this Mac. Before it has written any, this browser decides. */
export function hours24(day: DayView | null): boolean {
    return day?.hours24 ?? new Intl.DateTimeFormat(undefined, { hour: "numeric" }).resolvedOptions().hour12 !== true;
}
