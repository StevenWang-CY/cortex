/**
 * The worker ends, or Chrome refuses, at any call it makes while a change is made
 * or taken back. Whatever happens, nothing is ever done twice, no receipt says
 * that nothing is there while something is, and an undo puts everything back.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { digestOf } from "../../worker/participant/tabs";
import { type Command, Extension, type Receipt } from "../support/extension";
import type { Tab } from "../support/chrome";
import type { Wanted } from "../support/commands";

type Kind = NonNullable<Wanted["capability"]>;
const KINDS: readonly Kind[] = ["open_url", "search_error", "highlight_tab"];
const WHEN = ["before", "after"] as const;
/** More calls than any change takes, and fewer than the shortest one does. */
const ENOUGH = 60, FEWEST = 4;

interface Scene {
    readonly extension: Extension;
    readonly first: Tab;
    readonly wanted: Partial<Wanted>;
}

async function scene(kind: Kind): Promise<Scene> {
    const extension = await Extension.up(), { chrome } = extension;
    const [first] = chrome.tabs;
    if (!first) throw new Error("there is no window");
    const other = chrome.open("https://other.test/", { active: false });
    await extension.settles();
    if (kind === "search_error") return { extension, first, wanted: { capability: kind, target: "why" } };
    if (kind === "open_url") return { extension, first, wanted: { capability: kind, target: "https://docs.parser.test/split" } };
    return { extension, first, wanted: { capability: kind, metadata: { tab_id: other.id, page: await digestOf("https://other.test/") } } };
}

/** From now on the worker ends before or after its so-and-so-many-th call. Says at which one, once it has. */
function dies({ chrome }: Extension, when: typeof WHEN[number], at: number): { point: string } {
    const death = { point: "" };
    let count = 0;
    chrome.around = async (call, work) => {
        count += 1;
        if (count !== at) return work();
        // Also a refusal is an answer that nobody hears any more.
        if (when === "after") await Promise.resolve(work()).catch(() => undefined);
        chrome.over = true;
        death.point = `${when} ${at}, ${call}`;
        return new Promise(() => undefined);
    };
    return death;
}

/** Whoever has died starts again, and Cortex says hello. */
async function revive(extension: Extension): Promise<void> {
    extension.chrome.works();
    await extension.naps();
}

const standing = ({ chrome }: Extension) => chrome.tabs.filter(({ id }) => chrome.opened.includes(id)).length;
const isBack = ({ extension, first }: Scene) => standing(extension) === 0 && extension.chrome.front === first;
const says = (receipts: readonly Receipt[]) => receipts.map(({ phase, status, error_code }) => `${phase} ${status} ${error_code ?? ""}`).join(", ");
/** Whoever says that nothing is there has to be right. */
function isHonest(all: Scene): boolean {
    const last = all.extension.receipts.at(-1);
    const claims = last !== undefined && last.disposition !== "left"
        && (JSON.parse(last.inverse_payload_json) as { readonly noEffect?: boolean }).noEffect === true;
    return !claims || isBack(all);
}

afterEach(() => { vi.useRealTimers(); });

describe.each(KINDS)("%s", (kind) => {
    it("is made once at the most, and is taken back whole, wherever the worker ends", async () => {
        const bad: string[] = [];
        for (const when of WHEN) for (let at = 1; at < ENOUGH; at += 1) {
            const all = await scene(kind), { extension } = all;
            const death = dies(extension, when, at);
            const [, command] = await extension.does(all.wanted);
            if (!death.point) { expect(at).toBeGreaterThan(FEWEST); break; }
            await revive(extension);
            // It may come once more, because nobody has heard what became of it.
            await extension.says("INTERVENTION_APPLY", command);
            if (extension.chrome.opened.length > 1 || !isHonest(all)) bad.push(`doing, ${death.point}: opened ${extension.chrome.opened.length}: ${says(extension.receipts)}`);
            const undone = await extension.undoes(command);
            if (!isBack(all) || !undone || undone.status === "failed") bad.push(`undone, ${death.point}: ${standing(extension)} left: ${says(extension.receipts)}`);
        }
        expect(bad).toEqual([]);
    });

    it("is taken back whole, wherever the worker ends while it does that", async () => {
        const bad: string[] = [];
        for (const when of WHEN) for (let at = 1; at < ENOUGH; at += 1) {
            const all = await scene(kind), { extension } = all;
            const [, command] = await extension.does(all.wanted);
            const death = dies(extension, when, at);
            await extension.undoes(command);
            if (!death.point) { expect(at).toBeGreaterThan(FEWEST); break; }
            await revive(extension);
            await extension.undoes(command);
            const last = extension.receipts.at(-1);
            if (!isBack(all) || !last || last.phase !== "restore" || last.status === "failed") bad.push(`${death.point}: ${standing(extension)} left: ${says(extension.receipts)}`);
        }
        expect(bad).toEqual([]);
    });

    it("survives two deaths, one while it is made and one on the way back", async () => {
        const bad: string[] = [];
        for (const when of WHEN) for (let one = 1; one < ENOUGH; one += 2) {
            let reached = false;
            for (let two = 1; two < ENOUGH; two += 3) {
                const all = await scene(kind), { extension } = all;
                const first = dies(extension, when, one);
                const [, command] = await extension.does(all.wanted);
                reached = first.point !== "";
                extension.chrome.works();
                await extension.sleeps();
                const second = dies(extension, when === "before" ? "after" : "before", two);
                await comesBack(extension, command);
                if (second.point) {
                    await revive(extension);
                    await extension.undoes(command);
                }
                const last = extension.receipts.filter(({ phase }) => phase === "restore").at(-1);
                if (!isBack(all) || extension.chrome.opened.length > 1 || !last || last.status === "failed") bad.push(`${first.point}; ${second.point}: ${standing(extension)} left: ${says(extension.receipts)}`);
                if (!second.point) break;
            }
            if (!reached) { expect(one).toBeGreaterThan(FEWEST); break; }
        }
        expect(bad).toEqual([]);
    }, 60_000);

    it.each([1, 2, 100])("is honest, and taken back in the end, when %i calls in a row fail", async (length) => {
        const bad: string[] = [];
        for (const how of WHEN) for (const phase of ["doing", "undoing"] as const) for (let at = 1; at < ENOUGH; at += 1) {
            const all = await scene(kind), { extension } = all, { chrome } = extension;
            const done = phase === "undoing" ? await extension.does(all.wanted) : null;
            let count = 0;
            chrome.around = async (call, work) => {
                count += 1;
                const fails = count >= at && count < at + length;
                if (fails && how === "before") throw new Error(`refused: ${call}`);
                const answer = await work();
                if (fails) throw new Error(`refused, although it was done: ${call}`);
                return answer;
            };
            const [, command] = done ?? await extension.does(all.wanted);
            if (done) await extension.undoes(command);
            if (count < at) { expect(at).toBeGreaterThan(length > FEWEST ? 1 : FEWEST); break; }
            if (!isHonest(all)) bad.push(`${phase}, ${how} ${at}: ${says(extension.receipts)}`);
            chrome.works();
            for (let again = 1; again <= 3; again += 1) await extension.undoes(command, { id: `undo-again-${again}` });
            if (!isBack(all) || !isHonest(all)) bad.push(`${phase}, ${how} ${at}, after three undos: ${standing(extension)} left: ${says(extension.receipts)}`);
        }
        expect(bad).toEqual([]);
    }, 60_000);
});

it("never tells a tab somebody was on to close twice, wherever the worker ends, and says what is so", async () => {
    const bad: string[] = [];
    for (const when of WHEN) for (let at = 1; at < ENOUGH; at += 1) {
        const all = await scene("open_url"), { extension } = all, { chrome } = extension;
        const [, command] = await extension.does(all.wanted);
        await extension.passes(60_000);
        const tab = chrome.tab(chrome.opened[0]);
        chrome.look(tab);
        chrome.types(tab);
        const death = dies(extension, when, at);
        await extension.undoes(command);
        // The last call is the one that is never answered.
        if (!death.point) { expect(at).toBeGreaterThanOrEqual(FEWEST); break; }
        await revive(extension);
        await extension.undoes(command);
        await extension.passes(20_000);
        const last = extension.receipts.at(-1), there = chrome.tabs.includes(tab);
        const told = chrome.calls.filter((call) => call === "tabs.remove").length;
        if (told > 1 || !there || last?.disposition === "undone" || last?.disposition === "gone") bad.push(`${death.point}: told ${told} times, there ${there}: ${says(extension.receipts)}`);
    }
    expect(bad).toEqual([]);
});

/** The worker may end at any moment of this, also before Cortex has said hello. */
async function comesBack(extension: Extension, command: Command): Promise<void> {
    await extension.wakes();
    if (extension.chrome.over || extension.line.readyState !== 0) return;
    await extension.meets().catch(() => undefined);
    if (!extension.chrome.over) await extension.undoes(command);
}
