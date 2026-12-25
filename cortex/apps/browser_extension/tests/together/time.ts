/**
 * Time that is played. Every clock in a page, in the worker or in the editor is ahead by so many
 * milliseconds, and whatever waits for two seconds or longer happens when that clock says so. Shorter
 * waits belong to a drawing or to a press, and take as long as ever.
 *
 * It runs there and not here, so it may use nothing from outside of itself.
 */
export function playTime(ahead: number): void {
    interface Later { due: number; timer: unknown; readonly rings: () => void }
    interface Alarms { create(name: string, about: { when?: number; delayInMinutes?: number; periodInMinutes?: number }): unknown }
    interface Here {
        movesTime?: (ahead: number) => void;
        Date: DateConstructor;
        document?: Document;
        chrome?: { alarms?: Alarms };
        setTimeout: (what: (...about: unknown[]) => void, ms?: number, ...about: unknown[]) => unknown;
        clearTimeout: (timer: unknown) => void;
    }
    const LONG_MS = 2_000, LONGEST_MS = 2 ** 31 - 1;
    const here = globalThis as unknown as Here;
    if (here.movesTime) {
        here.movesTime(ahead);
        return;
    }
    const Real = Date, began = ahead, wait = here.setTimeout.bind(globalThis), stop = here.clearTimeout.bind(globalThis);
    const now = (): number => Real.now() + ahead;

    here.Date = class extends Real {
        constructor(...at: readonly unknown[]) {
            super(...((at.length > 0 ? at : [now()]) as [number]));
        }

        static override now(): number { return now(); }
    } as unknown as DateConstructor;
    if (!here.document) {
        // On a page it is held against the time of a press, and that nobody can play.
        const passed = performance.now.bind(performance);
        performance.now = () => passed() + ahead - began;
    }

    const later = new Map<unknown, Later>();
    const ring = (id: unknown): void => {
        const one = later.get(id);
        later.delete(id);
        one?.rings();
    };
    here.setTimeout = (what, ms = 0, ...about) => {
        if (!(ms >= LONG_MS)) return wait(what, ms, ...about);
        const id = wait(() => { ring(id); }, Math.min(ms, LONGEST_MS));
        later.set(id, { due: now() + ms, timer: id, rings: () => { what(...about); } });
        return id;
    };
    here.clearTimeout = (id) => {
        stop(later.get(id)?.timer);
        later.delete(id);
        stop(id);
    };

    // An alarm of the browser goes by the clock of the computer.
    const alarms = here.document ? undefined : here.chrome?.alarms, times = new Map<string, number>();
    const create = alarms?.create.bind(alarms);
    if (alarms && create) {
        alarms.create = (name, about) => {
            if (about.when === undefined) return create(name, about);
            times.set(name, about.when);
            return create(name, { ...about, when: about.when - ahead });
        };
    }

    here.movesTime = (to) => {
        if (to === ahead) return;
        ahead = to;
        for (const [id, one] of [...later]) {
            stop(one.timer);
            one.timer = wait(() => { ring(id); }, Math.min(Math.max(0, one.due - now()), LONGEST_MS));
        }
        for (const [name, when] of times) {
            if (when <= now()) times.delete(name);
            create?.(name, { when: Math.max(when - ahead, Real.now()) });
        }
        // Whoever draws a day looks at the clock again when somebody comes back to it.
        here.document?.dispatchEvent(new Event("visibilitychange"));
    };
}
