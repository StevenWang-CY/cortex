import type { ComponentProps } from "preact";
import { Timetable } from "@shared/ui/timetable";

/** A day across the whole page. It keeps `--side` free, and in a narrow page its lines are as light as in the window of the app. */
export function Day(props: Omit<ComponentProps<typeof Timetable>, "size" | "margin">) {
    return props.width <= 700 ? <Timetable {...props} size="window" margin={24} /> : <Timetable {...props} size="page" margin={56} />;
}
