import type { Memento } from "vscode";
import type { Refused } from "@countermand/participant";
import { type Allowed as Said, AT_FIRST, refusal, told } from "@shared/wire/allowed";
import type { Payload } from "@shared/wire/envelope";

const KEPT = "cortex.allowed";

/** Whether Cortex may change anything here at the moment. It is remembered, or a reload would forget a "no". */
export class Allowed {
    private said: Said;

    /** `memory` is the same for all windows, as Cortex is. */
    constructor(private readonly memory: Memento) {
        this.said = memory.get<Said>(KEPT) ?? AT_FIRST;
    }

    /** The settings, as the Cortex process of this name has them. */
    async say(settings: Payload, epoch: string): Promise<void> {
        this.said = told(this.said, settings, epoch);
        await this.memory.update(KEPT, this.said);
    }

    /** Why a change that was agreed to under this consent is not made. */
    refusal(consent: number): Refused | null {
        return refusal(this.said, consent);
    }
}
