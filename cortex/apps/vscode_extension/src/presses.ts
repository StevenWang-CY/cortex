/** What somebody pressed in the panel, on its way to Cortex. */
import type { Said } from "@shared/wire/envelope";
import { doubleClicks, pickUpAct, suggestionAct } from "@shared/wire/presses";
import type { Press } from "./panel/between";

type Told = Exclude<Press, { type: "ready" | "app" }>;

export class Presses {
    private readonly isDouble = doubleClicks();
    /** It takes a moment to name a press. Meanwhile the next one must not overtake it. */
    private last: Promise<unknown> = Promise.resolve();

    /** `instance` is what Cortex calls this window. It tells its presses from those on any other surface. */
    constructor(private readonly instance: string, private readonly say: (type: Said, payload: object) => boolean) {}

    tell(press: Told): void {
        const at = Date.now();
        if (press.type === "pick up" && this.isDouble(JSON.stringify(press.act), at)) return;
        this.last = this.last.then(() => this.send(press, at));
    }

    private async send(press: Told, at: number): Promise<void> {
        const { instance } = this;
        if (press.type === "suggestion") this.say("SUGGESTION_ACT", await suggestionAct(press.act, press.rev, instance));
        else if (press.type === "pick up") this.say("PICK_UP_ACT", await pickUpAct(press.act, at, instance));
        else if (press.type === "goal") this.say("GOAL_SET", { title: press.title });
        else this.say("PAUSE_ACT", press.act);
    }
}
