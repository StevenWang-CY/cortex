/** This browser as the subject of the stories in `contracts/participant`: the whole worker, and only Chrome is made of memory. */
import { vi } from "vitest";
import type { Death, Deed, Frame, Point, Receipt, Subject } from "../../../../../packages/countermand/ts/test/vector-runner";
import type { Chrome, Tab } from "./chrome";
import { Extension } from "./extension";

/** A page is opened in two steps, and the worker can die after either. */
export type Made = "once the tab is there" | "once it shows the page";

interface Entry { readonly step: string; readonly phase: string }

export class BrowserUnderTest implements Subject {
    private readonly extension: Extension;
    private readonly chrome: Chrome;
    private readonly first: Tab;
    private dying: Death | null = null;
    private stuck = 0;
    private phases: Record<string, string> = {};
    /** Steps whose tab was written down already. */
    private readonly known = new Set<string>();

    constructor(instance: string, wall: number, private readonly step: Made = "once it shows the page") {
        this.extension = new Extension(wall);
        this.chrome = this.extension.chrome;
        void this.chrome.local.set({ cortex_client_instance_id_v1: instance });
        this.first = this.chrome.window();
        this.chrome.around = (call, work, args) => this.pass(call, work, args);
    }

    async connect(coordinator: string): Promise<void> {
        // The line is lost, and somebody opens a page. That does not have to wait for the clock.
        if (this.chrome.calls.length === 0 || this.chrome.over) {
            await this.extension.sleeps();
            await this.extension.wakes();
        } else {
            await this.extension.hangsUp();
            await this.extension.press({ type: "look", build: this.chrome.folder.build });
        }
        await this.extension.meets({ epoch: coordinator, day: null, settings: null });
        await this.look();
    }

    async restart(coordinator: string): Promise<void> {
        await this.extension.sleeps();
        await this.connect(coordinator);
    }

    async deliver({ type, payload }: Frame): Promise<void> {
        await this.extension.says(type, payload);
        await this.look();
    }

    die(at: Death): void { this.dying = at; }
    wait(milliseconds: number): void { vi.setSystemTime(Date.now() + milliseconds); }
    allow(yes: boolean): Promise<void> { return this.extension.says("SETTINGS_SYNC", { execution_mode: yes ? "authorized" : "suggest_only" }); }
    consent(revision: number): Promise<void> { return this.extension.says("SETTINGS_SYNC", { minimum_consent_revision: revision }); }
    obstacles(count: number): void { this.stuck = count; }
    damage(): Promise<void> { return this.chrome.local.set({ journal: "{ unreadable" }); }

    async person(does: Deed): Promise<void> {
        for (const tab of this.theirs()) {
            if (does === "closes it") this.chrome.close(tab);
            else this.chrome.look(tab);
            if (does === "makes it their own") this.chrome.go(tab, "https://example.com/somewhere/else");
        }
        await this.extension.settles();
    }

    receipts(): readonly Receipt[] { return this.extension.receipts as unknown as Receipt[]; }
    standing(): number { return this.theirs().length; }
    made(): number { return this.chrome.opened.length; }
    untouched(): boolean { return this.chrome.tabs.includes(this.first); }
    journal(): Record<string, string> { return this.phases; }

    private theirs(): Tab[] { return this.chrome.tabs.filter(({ id }) => this.chrome.opened.includes(id)); }

    private async look(): Promise<void> {
        const { journal } = await this.chrome.local.get("journal");
        this.phases = Object.fromEntries(entriesOf(journal).map(({ step, phase }) => [step, phase]));
    }

    /** Every call the worker makes to Chrome comes through here, and some of them are the points of a story. */
    private async pass(call: string, work: () => unknown, [values]: readonly unknown[]): Promise<unknown> {
        const point = this.pointOf(call, values);
        await this.dies("before", point);
        if (call === "tabs.remove" && this.stuck > 0) {
            this.stuck -= 1;
            throw new Error("Tabs cannot be edited right now (user may be dragging a tab).");
        }
        const answer = await work();
        await this.dies("after", point);
        return answer;
    }

    private pointOf(call: string, values: unknown): Point | null {
        if (call === "tabs.remove") return "undo";
        if (call === (this.step === "once the tab is there" ? "tabs.create" : "tabs.update")) return "make";
        if (call !== "storage.local.set" || typeof values !== "object" || values === null || !("journal" in values)) return null;
        // What a write is about is the last entry in it.
        const { step, phase } = entriesOf(values.journal).at(-1) ?? { step: "", phase: "" };
        if (phase === "done") return "finish";
        if (phase === "undone" || phase === "left") return "close";
        if (phase !== "begun" || this.known.has(step)) return null;
        // The second time it is about the number of the tab, and that is part of making it.
        this.known.add(step);
        return "begin";
    }

    private async dies(when: keyof Death, point: Point | null): Promise<void> {
        if (point === null || this.dying?.[when] !== point) return;
        this.dying = null;
        this.chrome.over = true;
        await new Promise(() => undefined);
    }
}

function entriesOf(journal: unknown): readonly Entry[] {
    return (journal as { readonly entries?: readonly Entry[] } | undefined)?.entries ?? [];
}
