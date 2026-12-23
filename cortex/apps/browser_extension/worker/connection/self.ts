/** Who this browser is, to Cortex. */

export interface Self {
    readonly client_type: "chrome" | "edge";
    /** Names this installation for good: only the browser that made a change can take it back. */
    readonly client_instance_id: string;
}

const KEPT = "cortex_client_instance_id_v1";
const FORM = /^[A-Za-z0-9._:-]{8,128}$/;

export async function self(): Promise<Self> {
    const kept: unknown = (await chrome.storage.local.get(KEPT))[KEPT];
    if (typeof kept === "string" && FORM.test(kept)) return { client_type: browser(), client_instance_id: kept };
    const made = `browser_${crypto.randomUUID()}`;
    await chrome.storage.local.set({ [KEPT]: made });
    return { client_type: browser(), client_instance_id: made };
}

interface Brands { readonly userAgentData?: { readonly brands?: readonly { readonly brand: string }[] }; readonly userAgent?: string }

/** Both browsers run the same files. Only the browser itself knows which one it is. */
export function browser(about: Brands = navigator as Brands): Self["client_type"] {
    const named = about.userAgentData?.brands?.some(({ brand }) => brand === "Microsoft Edge") ?? false;
    return named || /\bEdg\//.test(about.userAgent ?? "") ? "edge" : "chrome";
}
