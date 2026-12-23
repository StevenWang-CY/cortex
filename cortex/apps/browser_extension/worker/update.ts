/** Notices that the app has replaced the files of this extension; see `between/build.ts`. */
import { renew } from "../between/build";

/** What the build writes beside its scripts. */
interface Beside { readonly build: string; readonly files: readonly string[] }

/** `first` is done before the extension is loaded anew, if it is. */
export async function lookForUpdate(first: () => Promise<void>): Promise<void> {
    const beside = await (await read("build.json")).json() as Beside;
    if (beside.build === BUILD) return;
    // Somebody may be copying the app at this moment. Out of half a folder the
    // browser would load nothing, and nobody would be left to notice. Without one
    // of the files this throws, and the next one who looks finds all of them.
    await Promise.all(beside.files.map(read));
    await renew(beside.build, first);
}

/** Throws if it is not there. */
async function read(file: string): Promise<Response> {
    return fetch(chrome.runtime.getURL(file), { cache: "no-store" });
}
