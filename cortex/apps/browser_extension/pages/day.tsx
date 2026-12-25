import type { ComponentProps } from "preact";
import { Timetable } from "@shared/ui/timetable";
import { bare } from "./today";

type Props = Omit<ComponentProps<typeof Timetable>, "size" | "margin" | "unsaid"> & {
    /** The lines of this day may be seen, its words may not. */
    hidden?: boolean;
};

/** A day across the whole page. It keeps `--side` free, and in a narrow page its lines are as light as in the window of the app. */
export function Day({ table, hidden = false, ...props }: Props) {
    const look = props.width <= 700 ? { size: "window", margin: 24 } as const : { size: "page", margin: 56 } as const;
    return <Timetable {...props} {...look} table={hidden ? bare(table) : table} unsaid={hidden ? table.lanes ?? [] : []} />;
}
