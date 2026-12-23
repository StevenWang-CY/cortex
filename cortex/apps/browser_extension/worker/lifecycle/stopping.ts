/**
 * How Cortex is ended, step by step.
 *
 * First it is asked, so that it can put back what it has changed, write its
 * last lines and close its files. Then the native host looks from outside whether
 * it is really gone, and helps if it is not. That it stopped answering proves
 * nothing: only whoever can see the process may say so.
 */

/** What Cortex needs at most to end by itself. */
const GRACE_MS = 20_000;
const LOOK_MS = 500;

export interface Ways {
    /** Ask Cortex to end by itself. Throws if it could not be asked. */
    ask(): Promise<void>;
    /** Whether something still answers there. Does not throw. */
    answers(): Promise<boolean>;
    /** Let the native host end it and look. Throws unless it saw that nothing is left. */
    end(): Promise<void>;
    now(): number;
    pause(milliseconds: number): Promise<void>;
}

/** True only if somebody has seen that Cortex is gone. */
export async function stop(ways: Ways): Promise<boolean> {
    // If it cannot be asked, the native host still can end it.
    await ways.ask().catch(() => undefined);
    const until = ways.now() + GRACE_MS;
    while (ways.now() < until && await ways.answers()) await ways.pause(LOOK_MS);
    return ways.end().then(() => true, () => false);
}
