/**
 * Which browser the tests start: Playwright's own, or the one that `BROWSER` names.
 *
 * On a Mac it is always the first. A browser that people install may write to the
 * login keychain whatever it is told, and Edge does. Its home was made up for the
 * test and has no keychain, so macOS puts "Keychain Not Found" in front of whoever
 * sits there, with a button that resets their keychains. And its updater goes into
 * the system's list of jobs, in place of theirs.
 */
export function named(browser = process.env.BROWSER, system: string = process.platform): string | undefined {
    if (browser && system === "darwin") throw new Error("on a Mac the tests start Playwright's Chromium only: unset BROWSER (tests/support/program.ts says why)");
    return browser || undefined;
}
