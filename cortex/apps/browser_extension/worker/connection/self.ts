/** Who this browser is, to Cortex. */
import { browser } from "../../between/browser";
import * as disk from "../disk";
import { once } from "../once";

export interface Self {
    readonly client_type: "chrome" | "edge";
    /** Names this installation for good: only the browser that made a change can take it back. */
    readonly client_instance_id: string;
}

export const SELF = "cortex_client_instance_id_v1";
const FORM = /^[A-Za-z0-9._:-]{8,128}$/;

/** Whoever asks first gives it its name, and there is only one. */
export const self = once(async (): Promise<Self> => {
    const { [SELF]: kept } = await disk.read(SELF);
    if (typeof kept === "string" && FORM.test(kept)) return { client_type: browser(), client_instance_id: kept };
    const made = `browser_${crypto.randomUUID()}`;
    await disk.write({ [SELF]: made });
    return { client_type: browser(), client_instance_id: made };
});
