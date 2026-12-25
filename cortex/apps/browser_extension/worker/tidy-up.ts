/**
 * Clears away what earlier versions kept in this browser. Nobody reads it any
 * more, and some of it was about the person: totals of their days, pages they
 * had been on, sites whose text they had let Cortex read.
 *
 * Every worker looks whether that has been done. Chrome does not say that there
 * was an update when the app has replaced the files behind its back.
 */
import { NEW_TAB } from "../between/snapshot";
import * as disk from "./disk";

export const TIDIED = "tidied";
const OLD = [
    "cortex.lastRecap", "cortex.lastRecapTimestamp", "cortex.dismissedRecapSessionId",
    "cortex.lastTrends", "cortex.lastTrendsTimestamp", "cortex_daily_stats",
    "cortex_activities", "cortex_leetcode_session", "cortex_sessions",
    "cortex_auto_focus_state", "cortex_page_context_origins", "cortex_pulse_motion_paused",
    "cortex_onboarded", "cortex_debug", "cortex_newtab_disabled",
];
const OLD_ALARMS = ["cortex-keepalive", "cortex-activity-cleanup", "cortex-trends-refresh", "cortex-break-timer"];

export async function tidyUp(): Promise<void> {
    const { [TIDIED]: done, cortex_newtab_disabled: off } = await disk.read(TIDIED, "cortex_newtab_disabled");
    if (done === true) return;
    // Whoever had switched off the old new tab page does not want this one either.
    if (off === true) await disk.write({ [NEW_TAB]: false });
    await disk.write(Object.fromEntries(OLD.map((name) => [name, undefined])));
    await Promise.all(OLD_ALARMS.map((name) => chrome.alarms.clear(name)));
    await disk.write({ [TIDIED]: true });
}
