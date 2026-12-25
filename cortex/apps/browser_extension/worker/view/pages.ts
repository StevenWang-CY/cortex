/** Which of our own pages somebody can see at this moment. Each has a line to the worker for as long as that is so. */
import { IN_SIGHT } from "../../between/messages";

export class Pages {
    private readonly lines = new Set<chrome.runtime.Port>();

    /** `seen` is told with each change whether there is one. */
    constructor(private readonly seen: (any: boolean) => void) {}

    /** A script on a site can have a line as well, and that is none of these. */
    comes(line: chrome.runtime.Port): void {
        if (line.name !== IN_SIGHT || !line.sender?.url?.startsWith(chrome.runtime.getURL(""))) {
            line.disconnect();
            return;
        }
        this.lines.add(line);
        line.onDisconnect.addListener(() => {
            this.lines.delete(line);
            this.seen(this.lines.size > 0);
        });
        this.seen(true);
    }
}
