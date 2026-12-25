import { untilNextMinute } from "./today";

/** Draw again once a minute, and only while somebody can see it: the marker moves on. Also when they come back, and when a scrollbar takes some of the width. */
export function keepTime(draw: () => void): void {
    let tick = 0;
    const wait = (): void => {
        clearTimeout(tick);
        if (!document.hidden) tick = window.setTimeout(() => { draw(); wait(); }, untilNextMinute(Date.now()));
    };
    new ResizeObserver(draw).observe(document.documentElement);
    document.addEventListener("visibilitychange", () => { draw(); wait(); });
    wait();
}
