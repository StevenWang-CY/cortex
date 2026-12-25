/**
 * What somebody pressed on one of our pages, on its way to Cortex. Every press has
 * a name by which Cortex knows it again: see `@shared/wire/presses`.
 */
import type { PauseAct } from "@shared/generated/cortex_schemas";
import type { Said } from "@shared/wire/envelope";
import { doubleClicks, pickUpAct, suggestionAct } from "@shared/wire/presses";
import type { Agreed, Picked } from "../between/messages";

const LONGEST_GOAL = 200;

interface Ports {
    /** Send it, and say whether Cortex can hear it. */
    readonly say: (type: Said, payload: object) => Promise<boolean>;
    /** This installation's name. It tells its presses from those on any other surface. */
    readonly instance: () => Promise<string>;
    /** The time on the wall: another worker must not give the same name to another press. */
    readonly now: () => number;
}

export class Presses {
    private readonly isDouble = doubleClicks();

    constructor(private readonly ports: Ports) {}

    /** `rev` is the document that was on the screen. What it said is what the person agrees to. */
    async suggestion({ rev, ...act }: Agreed): Promise<boolean> {
        return this.ports.say("SUGGESTION_ACT", await suggestionAct(act, rev, await this.ports.instance()));
    }

    async pickUp(act: Picked): Promise<boolean> {
        const at = this.ports.now();
        if (this.isDouble(JSON.stringify(act), at)) return true;
        return this.ports.say("PICK_UP_ACT", await pickUpAct(act, at, await this.ports.instance()));
    }

    pause(act: PauseAct): Promise<boolean> {
        return this.ports.say("PAUSE_ACT", act);
    }

    /** An empty goal is none. */
    goal(title: string): Promise<boolean> {
        return this.ports.say("GOAL_SET", { title: title.trim().slice(0, LONGEST_GOAL) });
    }
}
