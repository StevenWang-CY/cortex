/**
 * What Cortex may change here at the moment, as it has said itself: whether anything at
 * all, and how old a consent may be to count.
 *
 * A browser and an editor write that down, or whoever begins anew would forget a "no".
 * Where they do is their own affair.
 */
import type { Refused } from "@countermand/participant";
import type { Payload } from "./envelope";

export interface Allowed {
    readonly mode: string;
    /** Approvals given under an older consent than this were withdrawn since. */
    readonly consent: number;
    /** The process that said so. Another one may count from the beginning. */
    readonly epoch: string;
}

/** Before Cortex has said anything. A command is itself proof that somebody has agreed. */
export const AT_FIRST: Allowed = { mode: "authorized", consent: 0, epoch: "" };

/** What holds once the Cortex process of this name has told its settings. */
export function told(before: Allowed, { execution_mode: mode, minimum_consent_revision: consent }: Payload, epoch: string): Allowed {
    const oldest = typeof consent === "number" ? consent : 0;
    return {
        mode: typeof mode === "string" ? mode : before.mode,
        consent: before.epoch === epoch ? Math.max(before.consent, oldest) : oldest,
        epoch,
    };
}

/** Why a change that was agreed to under this consent is not made. */
export function refusal(allowed: Allowed, consent: number): Refused | null {
    if (allowed.mode === "suggest_only") {
        return { kind: "refused", code: "execution_mode_denied", detail: "Cortex may only suggest at the moment" };
    }
    if (consent < allowed.consent) {
        return { kind: "refused", code: "consent_withdrawn", detail: "You have taken this permission back since" };
    }
    return null;
}
