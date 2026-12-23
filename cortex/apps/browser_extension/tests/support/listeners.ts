/**
 * All pages in a test file share one document. This remembers what each of them
 * listens to, so that it can be taken away with the page.
 */
import { vi } from "vitest";

type Listener = EventListenerOrEventListenerObject;
type How = boolean | AddEventListenerOptions | undefined;

export class Listeners {
    private readonly added: (() => void)[] = [];
    /** Everything that was ever listened to, as "document: click". */
    readonly names: string[] = [];

    constructor() {
        for (const [name, target] of Object.entries({ document, window }) as [string, EventTarget][]) {
            const add = target.addEventListener.bind(target);
            vi.spyOn(target, "addEventListener").mockImplementation((type: string, listener: Listener | null, how?: How) => {
                this.names.push(`${name}: ${type}`);
                this.added.push(() => { target.removeEventListener(type, listener, how); });
                add(type, listener, how);
            });
        }
    }

    clear(): void { for (const remove of this.added.splice(0)) remove(); }
}
