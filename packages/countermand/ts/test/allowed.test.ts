/** What Cortex may change, as both extensions read it from its settings. */
import { describe, expect, it } from "vitest";
import { AT_FIRST, refusal, told } from "@shared/wire/allowed";

const settings = (mode?: unknown, consent?: unknown) => ({ execution_mode: mode, minimum_consent_revision: consent });

describe("what Cortex may change", () => {
    it("is what somebody has agreed to, before it has said anything", () => {
        expect(refusal(AT_FIRST, 0)).toBeNull();
    });

    it("is nothing while it may only suggest", () => {
        const allowed = told(AT_FIRST, settings("suggest_only", 0), "A");
        expect(refusal(allowed, 9)).toEqual({ kind: "refused", code: "execution_mode_denied", detail: "Cortex may only suggest at the moment" });
        // Settings that do not speak of it change nothing about it.
        expect(refusal(told(allowed, settings(), "A"), 9)).not.toBeNull();
        expect(refusal(told(allowed, settings("authorized", 0), "A"), 9)).toBeNull();
    });

    it("is nothing that was agreed to under a consent that was taken back", () => {
        const allowed = told(AT_FIRST, settings("authorized", 5), "A");
        expect([refusal(allowed, 5), refusal(allowed, 4)?.code, refusal(allowed, 4)?.detail]).toEqual([null, "consent_withdrawn", "You have taken this permission back since"]);
        // A word that comes late, or one without a number, gives nothing back. Another process counts for itself.
        for (const late of [3, undefined, "3"]) expect(told(allowed, settings("authorized", late), "A").consent).toBe(5);
        expect(told(allowed, settings("authorized", 3), "B").consent).toBe(3);
    });
});
