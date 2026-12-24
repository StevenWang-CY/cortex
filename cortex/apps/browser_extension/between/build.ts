/**
 * Every build of the extension has a mark, in its scripts and in a file beside
 * them.
 *
 * The app replaces the files while the browser goes on running what it has
 * loaded. Neither that nor starting the browser anew makes it load an unpacked
 * extension again: the old worker runs on beside the new pages, and even says
 * that it is the new version. So whoever finds another mark than their own has
 * the extension loaded anew.
 */
export const RENEWED = "renewed";

/**
 * Load the extension anew, and `first` do what has to be done before. Once for
 * each build: if that did not help, doing it again would not either.
 */
export async function renew(build: string, first: () => Promise<void> = () => Promise.resolve()): Promise<void> {
    const { [RENEWED]: before } = await chrome.storage.local.get(RENEWED);
    if (before === build) return;
    await chrome.storage.local.set({ [RENEWED]: build });
    await first();
    chrome.runtime.reload();
}
