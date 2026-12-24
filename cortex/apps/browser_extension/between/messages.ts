/**
 * What the worker is told: presses from the extension's own pages, and reports
 * from the scripts that run on the learning sites.
 */
import type { PauseAct, PickUpAct, SubmissionResult, SuggestionAct } from "@shared/generated/cortex_schemas";

/** A button on a suggestion, and which document it was on. */
export type Agreed = Omit<SuggestionAct, "request_id"> & { readonly rev: number };
/** Something to carry on with, here and now or tomorrow. */
export type Picked = Omit<PickUpAct, "request_id">;

/** Something a person did on one of our pages. */
export type Press =
    | { readonly type: "suggestion"; readonly act: Agreed }
    | { readonly type: "pause"; readonly act: PauseAct }
    | { readonly type: "pick up"; readonly act: Picked }
    | { readonly type: "goal"; readonly title: string }
    /** Minutes to be kept from distracting sites, 0 until told otherwise, null to let go. */
    | { readonly type: "stay"; readonly minutes: number | null }
    /** Let the site through after all, for as long as this stay lasts. */
    | { readonly type: "anyway"; readonly url: string }
    /** Always let this site through, or let it wait again. */
    | { readonly type: "site"; readonly name: string; readonly waits: boolean }
    /** One more is to wait: its host, or the address of a page on it. */
    | { readonly type: "another site"; readonly address: string }
    /** Turn back, although there is no page to go back to in this tab. */
    | { readonly type: "back" }
    | { readonly type: "start" }
    | { readonly type: "stop" }
    | { readonly type: "open" }
    /**
     * A page was opened, and it is of this build. If Cortex was not there a
     * moment ago, look again now.
     */
    | { readonly type: "look"; readonly build: string };

export type Place =
    | { readonly kind: "video"; readonly at: number; readonly of: number }
    | { readonly kind: "scroll"; readonly percent: number }
    | { readonly kind: "cell"; readonly at: number; readonly of: number }
    /** Open, but how far along nobody can tell. */
    | { readonly kind: "open" };

/** How far the person is on a page of a learning site. */
export interface Reading {
    readonly site: string;
    readonly what: "video" | "course_lecture" | "article" | "code_problem" | "notebook" | "slides";
    readonly title: string;
    readonly url: string;
    readonly place: Place;
    /** Seconds this page was in front since it was opened. */
    readonly seconds: number;
    /** When it was opened. Two reports with the same value are about the same visit. */
    readonly since: number;
    /** Finished, whatever the place says. */
    readonly done?: boolean;
}

/** A problem on LeetCode, from opening it to leaving it. */
export interface Problem {
    /** Its name in the address. */
    readonly id: string;
    readonly title: string;
    /** What LeetCode files it under. */
    readonly tags: readonly string[];
    /** Submissions that gave a wrong answer or an error. */
    readonly wrong: number;
    /** What was said about the last one. */
    readonly last: SubmissionResult | null;
    readonly accepted: boolean;
}

export type Report =
    | { readonly type: "reading"; readonly reading: Reading }
    | { readonly type: "problem"; readonly problem: Problem; readonly seconds: number; readonly since: number };

/** What a line is called that a page has to the worker for as long as somebody can see it. */
export const IN_SIGHT = "in sight";

/** Tell the worker. False if nothing came of it. What did come of it shows in the next snapshot. */
export async function tell(message: Press | Report): Promise<boolean> {
    try {
        return (await chrome.runtime.sendMessage(message)) === true;
    } catch {
        return false;
    }
}
