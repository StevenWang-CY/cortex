import type { Memento } from "vscode";
import type { Refused } from "@countermand/participant";
import type { Payload } from "@shared/wire/envelope";

/** What Cortex has said about changes. */
interface Said {
    readonly mode: string;
    /** Approvals given under an older consent than this were withdrawn since. */
    readonly consent: number;
    /** The process that said so. Another one may count from the beginning. */
    readonly epoch: string;
}

const KEPT = "cortex.allowed";
/** Before Cortex has said anything. A command is itself proof that somebody has agreed. */
const AT_FIRST: Said = { mode: "authorized", consent: 0, epoch: "" };

/** Whether Cortex may change anything here at the moment. It is remembered, or a reload would forget a "no". */
export class Allowed {
    private said: Said;

    /** `memory` is the same for all windows, as Cortex is. */
    constructor(private readonly memory: Memento) {
        this.said = memory.get<Said>(KEPT) ?? AT_FIRST;
    }

    /** The settings, as the Cortex process of this name has them. */
    async say({ execution_mode: mode, minimum_consent_revision: consent }: Payload, epoch: string): Promise<void> {
        const { said } = this, oldest = typeof consent === "number" ? consent : 0;
        this.said = {
            mode: typeof mode === "string" ? mode : said.mode,
            consent: said.epoch === epoch ? Math.max(said.consent, oldest) : oldest,
            epoch,
        };
        await this.memory.update(KEPT, this.said);
    }

    /** Why a change that was agreed to under this consent is not made. */
    refusal(consent: number): Refused | null {
        if (this.said.mode === "suggest_only") {
            return { kind: "refused", code: "execution_mode_denied", detail: "Cortex may only suggest at the moment" };
        }
        if (consent < this.said.consent) {
            return { kind: "refused", code: "consent_withdrawn", detail: "You have taken this permission back since" };
        }
        return null;
    }
}
