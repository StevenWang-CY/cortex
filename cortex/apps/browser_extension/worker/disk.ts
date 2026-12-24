/**
 * What the worker keeps on this disk, one thing at a time.
 *
 * What is removed from Chrome's store stays in its files until Chrome tidies them, and
 * nobody knows when that is. Only when all of it is cleared are the files thrown away. So
 * whoever has everything erased has it cleared, and what may stay is written anew. Until
 * then that lies in the memory of the browser, and nothing else is read or written. If the
 * worker ends in between, the next one brings it to an end first.
 */
const ERASING = "erasing";

type Values = Readonly<Record<string, unknown>>;

/** What there is under each name, as far as this worker has read or written it. */
const known = new Map<string, string | undefined>();
/** What stays of an erasing that is not over yet. Undefined until somebody has looked. */
let stays: Values | null | undefined;
let last: Promise<unknown> = Promise.resolve();

/** What is there under these names. Throws if it cannot be read: that is not the same as nothing. */
export function read<Name extends string>(...names: readonly Name[]): Promise<Readonly<Partial<Record<Name, unknown>>>> {
    return alone(async () => {
        const found: Values = await chrome.storage.local.get([...names]);
        for (const name of names) known.set(name, textOf(found[name]));
        return found as Partial<Record<Name, unknown>>;
    });
}

/** Keep each of these under its name, or nothing if it is undefined. What is there already is not written once more. */
export function write(values: Values): Promise<void> {
    return alone(async () => {
        const news = Object.entries(values).map(([name, value]) => ({ name, value, text: textOf(value) }))
            .filter(({ name, text }) => !known.has(name) || known.get(name) !== text);
        const [kept, gone] = [news.filter(({ text }) => text !== undefined), news.filter(({ text }) => text === undefined)];
        for (const { name } of news) known.delete(name);
        if (kept.length > 0) await chrome.storage.local.set(Object.fromEntries(kept.map(({ name, value }) => [name, value])));
        if (gone.length > 0) await chrome.storage.local.remove(gone.map(({ name }) => name));
        for (const { name, text } of news) known.set(name, text);
    });
}

/** Throw everything away but what has one of these names. */
export function erase(names: readonly string[]): Promise<void> {
    return only([...names]);
}

/** Keep all there is, and throw away what was there before it: whatever was removed or replaced can still be read in the files. */
export function anew(): Promise<void> {
    return only(null);
}

function only(names: string[] | null): Promise<void> {
    return alone(async () => {
        const found: Values = await chrome.storage.local.get(names);
        await chrome.storage.session.set({ [ERASING]: found });
        stays = found;
        await finish();
    });
}

function alone<Answer>(work: () => Promise<Answer>): Promise<Answer> {
    const mine = last.then(finish).then(work);
    last = mine.catch(() => undefined);
    return mine;
}

/** Bring an erasing to an end. As long as that fails, nobody writes anything, so nothing that stays grows old meanwhile. */
async function finish(): Promise<void> {
    if (stays === undefined) stays = ((await chrome.storage.session.get(ERASING))[ERASING] as Values | undefined) ?? null;
    if (stays === null) return;
    known.clear();
    await chrome.storage.local.clear();
    await chrome.storage.local.set(stays);
    await chrome.storage.session.remove(ERASING);
    stays = null;
}

function textOf(value: unknown): string | undefined {
    return value === undefined ? undefined : JSON.stringify(value);
}
