import type { Refused } from "@countermand/participant";
import { once } from "../once";

/** What Cortex has said about changes. */
interface Said {
    readonly mode: string;
    /** Approvals given under an older consent than this were withdrawn since. */
    readonly consent: number;
    /** The process that said so. Another one may count from the beginning. */
    readonly epoch: string;
}

const KEPT = "allowed";
/** Before Cortex has said anything. A command is itself proof that somebody has agreed. */
const AT_FIRST: Said = { mode: "authorized", consent: 0, epoch: "" };

/** Whether Cortex may change anything here at the moment. It is written down, or a worker that has slept would forget a "no". */
export class Allowed {
    private said: Said | null = null;
    private written = "";

    /** What was known before this worker began. It counts until Cortex says something new. */
    readonly open = once(async () => {
        const { [KEPT]: kept } = await chrome.storage.local.get(KEPT);
        this.said ??= (kept as Said | undefined) ?? AT_FIRST;
        this.written = JSON.stringify(kept ?? null);
    });

    /** The settings, as the Cortex process of this name has them. They count at once, also if they cannot be written down. */
    async say({ execution_mode: mode, minimum_consent_revision: consent }: Readonly<Record<string, unknown>>, epoch: string): Promise<void> {
        await this.open().catch(() => undefined);
        const said = this.said ?? AT_FIRST, oldest = typeof consent === "number" ? consent : 0;
        const next: Said = {
            mode: typeof mode === "string" ? mode : said.mode,
            consent: said.epoch === epoch ? Math.max(said.consent, oldest) : oldest,
            epoch,
        };
        this.said = next;
        const text = JSON.stringify(next);
        if (text === this.written) return;
        await chrome.storage.local.set({ [KEPT]: next });
        this.written = text;
    }

    /** Why a change that was agreed to under this consent is not made. */
    refusal(consent: number): Refused | null {
        const said = this.said ?? AT_FIRST;
        if (said.mode === "suggest_only") {
            return { kind: "refused", code: "execution_mode_denied", detail: "Changes are switched off in Cortex" };
        }
        if (consent < said.consent) {
            return { kind: "refused", code: "consent_withdrawn", detail: "You changed what Cortex may do after this was agreed to" };
        }
        return null;
    }
}
