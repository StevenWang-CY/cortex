import type { Refused } from "@countermand/participant";
import { type Allowed as Said, AT_FIRST, refusal, told } from "@shared/wire/allowed";
import type { Payload } from "@shared/wire/envelope";
import * as disk from "../disk";
import { once } from "../once";

export const ALLOWED = "allowed";

/** Whether Cortex may change anything here at the moment. It is written down, or a worker that has slept would forget a "no". */
export class Allowed {
    private said: Said | null = null;

    /** What was known before this worker began. It counts until Cortex says something new. */
    readonly open = once(async () => {
        const { [ALLOWED]: kept } = await disk.read(ALLOWED);
        this.said ??= (kept as Said | undefined) ?? AT_FIRST;
    });

    /** The settings, as the Cortex process of this name has them. They count at once, also if they cannot be written down. */
    async say(settings: Payload, epoch: string): Promise<void> {
        await this.open().catch(() => undefined);
        this.said = told(this.said ?? AT_FIRST, settings, epoch);
        await disk.write({ [ALLOWED]: this.said });
    }

    /** Why a change that was agreed to under this consent is not made. */
    refusal(consent: number): Refused | null {
        return refusal(this.said ?? AT_FIRST, consent);
    }
}
