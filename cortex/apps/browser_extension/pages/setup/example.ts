/** A day to look at, for whoever has none yet. The first stop of the app shows the same one, from `views/setup/example.py`. */
import type { Timetable } from "@shared/generated/cortex_schemas";

/** How heavy the line is where somebody stayed with one thing: it comes slowly and goes slowly. */
const IN_ONE_PIECE = [0, 0, 0, 8, 28, 55, 80, 95, 100, 100, 100, 95, 82, 60, 34, 12, 0, 0, 0];

/** On two Macs, from half past eight to twenty to six, on the day of this moment. It is over, so there is no marker. */
export function exampleDay(moment: number): Timetable {
    const day = new Date(moment);
    const at = (hour: number): number => new Date(day.getFullYear(), day.getMonth(), day.getDate(), 0, Math.round(hour * 60)).getTime();
    return {
        start: at(8), end: at(18), now: null,
        ticks: [8, 10, 12, 14, 16, 18].map((hour) => ({ at: at(hour), label: String(hour) })),
        lanes: [{ label: "One Mac", here: true }, { label: "Another" }],
        strokes: [
            { lane: 0, start: at(8.53), end: at(10.25) }, { lane: 0, start: at(10.48), end: at(10.9) },
            { lane: 1, start: at(11.35), end: at(12.7) }, { lane: 1, start: at(13), end: at(13.6) },
            { lane: 0, start: at(14), end: at(17.67), weight: IN_ONE_PIECE },
        ],
        underlined: [{ lane: 1, start: at(11.7), end: at(12.2), text: "the same error" }],
        marks: [{ lane: 1, at: at(12) }, { lane: 0, at: at(15) }],
        spoken: "An example: a day on two Macs, from half past eight to twenty to six. It goes over to the other Mac at eleven and comes back at two. Cortex spoke at twelve and at three.",
    };
}
