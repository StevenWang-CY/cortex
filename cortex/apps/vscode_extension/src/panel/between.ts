/** What the extension and the page of its panel say to each other. */
import type { PauseAct, PickUpAct, SuggestionAct } from "@shared/generated/cortex_schemas";
import type { Snapshot } from "../snapshot";

/** To the page: everything there is to draw. */
export interface Picture {
    readonly type: "picture";
    readonly snapshot: Snapshot;
}

/** From the page: what somebody pressed. */
export type Press =
    /** The page is there, for the first time or again. It has nothing to draw yet. */
    | { readonly type: "ready" }
    /** `rev` names the document that was on the screen. */
    | { readonly type: "suggestion"; readonly act: Omit<SuggestionAct, "request_id">; readonly rev: number }
    | { readonly type: "pause"; readonly act: PauseAct }
    /** An empty goal is none. */
    | { readonly type: "goal"; readonly title: string }
    | { readonly type: "pick up"; readonly act: Omit<PickUpAct, "request_id"> }
    /** The button that helps while Cortex cannot be heard, or the one that opens its window. */
    | { readonly type: "app" };
