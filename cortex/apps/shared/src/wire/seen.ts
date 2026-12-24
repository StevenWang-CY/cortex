/**
 * Tells Cortex whether somebody has the day in front of them in this browser or editor.
 *
 * As long as somebody has, Cortex looks every five seconds whether others can see the screen
 * as well. If they can, the next day that it sends has no words in it.
 */
export class Seen {
    private now = false;
    private heard = false;

    /** `say` sends it. False if Cortex cannot hear it. */
    constructor(private readonly say: (on: boolean) => boolean) {}

    is(on: boolean): void {
        this.now = on;
        this.tell();
    }

    /** Cortex is there again, and has heard nothing of it. */
    met(): void {
        this.heard = false;
        this.tell();
    }

    private tell(): void {
        if (this.now !== this.heard && this.say(this.now)) this.heard = this.now;
    }
}
