/** What a participant does with commands, and what it does when it dies over one. */
import { describe, expect, it } from "vitest";
import { CLOSED, type Entry, NOTHING_KEPT } from "@countermand/journal";
import { type Already, type Refused, sameMoment, type Stuck, WORD_HOLDS_MS, wordHolds } from "@countermand/participant";
import limits from "../../tests/limits.json";
import { doing, END, LETS_GO, Room, type Said, step, undoing } from "./room";

const BEGUN: Entry = {
    step: "lamp", grant: "grant-1", digest: "digest-1", ends: END, phase: "begun", inverse: { mark: "lamp 0" },
    word: null, said: 0, heard: false, place: { epoch: "A", at: 1 },
};
const PAUSED = { kind: "refused", code: "paused", detail: "Not now" } as const;
const numbers = (sent: readonly Said[]) => sent.map(({ to, number, says }) => [to, number, says]);

/** The process died over making a lamp, and nobody has looked yet what became of it. */
function afterADeath({ made }: { made: boolean }, entry: Entry = BEGUN): Room {
    const room = new Room({ entries: [entry] });
    if (made) {
        room.things.set("lamp 0", "as made");
        room.labels.add("lamp 0");
    }
    return room;
}

describe("dying", () => {
    it("at any point of a do leaves nothing unsaid, doubled or stuck", async () => {
        let visited: string[] = [];
        for (let fatal = 1, lived = false; !lived; fatal += 1) {
            const room = new Room();
            lived = await room.live(() => room.participant.do(doing()), fatal);
            visited = [...room.visited];
            // A command to do has one answer, and that is the first.
            expect(room.sent.filter(({ number }) => number !== 1), visited.join()).toEqual([]);
            const said = room.says(), there = room.things.size;
            // It says what there is, unless it died before anything was written down.
            if (said.length > 0) expect(there ? ["made", "unsure"] : ["unmade"], visited.join()).toContain(said.at(-1));
            else expect(room.kept.entries, visited.join()).toEqual([]);
            // The same command again changes nothing, unless it was never written down.
            await room.participant.do(doing());
            expect([room.made, room.things.size], visited.join()).toEqual(room.made ? [1, 1] : [0, 0]);
            // And an undo leaves nothing behind, for good.
            await room.participant.undo(undoing());
            expect(["undone", "gone", "nothing"], visited.join()).toContain(room.says().at(-1));
            await room.participant.do(doing());
            expect([room.things.size, room.troubles], visited.join()).toEqual([0, []]);
        }
        expect(visited).toEqual(["prepare", "write", "written", "make", "made", "write", "written", "write", "written"]);
    });

    it("at any point of an undo leaves nothing behind once it is asked for again", async () => {
        let visited: string[] = [];
        for (let fatal = 1, lived = false; !lived; fatal += 1) {
            const room = new Room();
            await room.participant.do(doing());
            await room.participant.heard([{ step: "lamp", said: 1 }]);
            room.says();
            lived = await room.live(() => room.participant.undo(undoing()), fatal);
            visited = [...room.visited];
            if (room.says().includes("undone")) expect(room.things.size, visited.join()).toBe(0);
            await room.participant.undo(undoing());
            expect(["undone", "gone"], visited.join()).toContain(room.says().at(-1));
            expect([room.things.size, room.phase(), room.troubles], visited.join()).toEqual([0, "undone", []]);
        }
        expect(visited).toEqual(["take back", "taken back", "write", "written"]);
    });

    it("while settling what an earlier death left open loses nothing that was found", async () => {
        let visited: string[] = [];
        for (let fatal = 1, lived = false; !lived; fatal += 1) {
            const room = afterADeath({ made: true });
            lived = await room.live(() => room.participant.connected("A"), fatal);
            visited = [...room.visited];
            expect([room.says().at(-1), room.phase()]).toEqual(["unsure", "begun"]);
            // What it has found once it finds again, also after the label has come off.
            room.labels.clear();
            await room.participant.undo(undoing());
            expect([room.says(), room.things.size]).toEqual([["undone"], 0]);
        }
        expect(visited).toEqual(["find", "write", "written"]);
    });

    it("loses nothing that was written down if nobody can look", async () => {
        const room = afterADeath({ made: true });
        room.fails.set("find", new Error("it is dark"));
        await room.participant.connected("A");
        expect([room.says(), room.kept.entries[0]?.inverse]).toEqual([["unsure"], BEGUN.inverse]);
        room.fails.clear();
        await room.participant.undo(undoing());
        expect([room.says(), room.things.size]).toEqual([["undone"], 0]);
    });

    it.each([[true, "undone", "undone"], [false, "nothing", "failed"]] as const)("may be followed by an undo before anybody has looked (%s)", async (made, says, phase) => {
        const room = afterADeath({ made });
        // By its label it can be found, but not taken away.
        const taken: unknown[] = [], { undo } = room.effects;
        room.effects.undo = (inverse, asked) => { taken.push(inverse); return undo(inverse, asked); };
        await room.participant.undo(undoing());
        expect([room.things.size, room.phase(), numbers(room.sent)]).toEqual([0, phase, [["undo-1", 2, says]]]);
        expect(taken).toEqual(made ? [{ mark: "lamp 0", seen: true }] : []);
    });
});

it("what an undo has found is found again the next time", async () => {
    const room = afterADeath({ made: true });
    room.fails.set("take back", new Error("locked"));
    await room.participant.undo(undoing());
    // The label comes off, and with it the way in which it was found.
    room.labels.clear();
    room.fails.clear();
    await room.participant.undo(undoing());
    expect([room.says(), room.things.size]).toEqual([["stuck", "undone"], 0]);
});

describe("reports", () => {
    it("are repeated until they are heard", async () => {
        const room = new Room();
        await room.participant.do(doing());
        const [first] = room.sent;
        await room.participant.connected("A");
        await room.participant.connected("A");
        expect(room.sent).toEqual([first, first, first]);
        await room.participant.heard([{ step: "lamp", said: 1 }]);
        room.says();
        await room.participant.connected("A");
        expect(room.says()).toEqual([]);
    });

    it.each([["do"], ["do, undo"], ["undo"], ["undo, undo again"], ["do, undo, undo again"]])("are heard by the number they carried (%s)", async (commands) => {
        const room = new Room();
        for (const command of commands.split(", ")) {
            await (command === "do" ? room.participant.do(doing()) : room.participant.undo(undoing([step()], { id: command })));
            await room.participant.heard(room.sent.map((body) => ({ step: body.step, said: body.number })));
        }
        room.says();
        await room.participant.connected("A");
        expect([room.says(), room.journal.unheard()]).toEqual([[], []]);
    });

    it("that cannot be sent keep nothing else from happening", async () => {
        const room = new Room();
        room.fails.set("send", new Error("nobody there"));
        await room.participant.do(doing([step("lamp"), step("chair")]));
        expect([room.things.size, room.troubles]).toEqual([2, ["nobody there", "nobody there"]]);
        room.fails.clear();
        await room.participant.connected("A");
        expect(room.says()).toEqual(["made", "made"]);
    });

    it("are the same if the same command comes twice", async () => {
        const room = new Room();
        for (const command of [doing(), doing()]) await room.participant.do(command);
        for (const command of [undoing(), undoing()]) await room.participant.undo(command);
        const [made, madeAgain, gone, goneAgain] = room.sent;
        expect([made?.says, gone?.says]).toEqual(["made", "undone"]);
        expect([madeAgain, goneAgain]).toEqual([made, gone]);
        expect(room.journal.get("lamp")?.word?.says).toBe("undone");
    });

    it("are numbered, and the higher number is the later word", async () => {
        const room = new Room();
        await room.participant.do(doing());
        room.fails.set("take back", new Error("locked"));
        await room.participant.undo(undoing());
        room.fails.clear();
        await room.participant.undo(undoing());
        await room.participant.undo(undoing([step()], { id: "undo-2" }));
        expect(numbers(room.sent)).toEqual([["grant-1", 1, "made"], ["undo-1", 2, "stuck"], ["undo-1", 3, "undone"], ["undo-2", 4, "gone"]]);
        expect(room.sent.at(-1)?.detail).toBe("It is gone already");
    });

    it("call the same obstacle no news, and another one news", async () => {
        const room = new Room();
        await room.participant.do(doing());
        const obstacles = ["busy", "busy", "locked", "busy"];
        room.effects.undo = async (): Promise<Stuck> => ({ kind: "stuck", code: obstacles.shift() ?? "", detail: "" });
        for (let attempt = 0; attempt < 4; attempt += 1) await room.participant.undo(undoing());
        expect(room.sent.map(({ number, code }) => [number, code])).toEqual([[1, ""], [2, "busy"], [2, "busy"], [3, "locked"], [4, "busy"]]);
        // To another command the same obstacle is an answer.
        obstacles.push("busy");
        await room.participant.undo(undoing([step()], { id: "undo-2" }));
        expect(numbers(room.sent).at(-1)).toEqual(["undo-2", 5, "stuck"]);
        expect(room.journal.get("lamp")?.word?.says).toBe("stuck: busy");
    });

    it("never run out of numbers, even if every attempt comes from another command", async () => {
        const room = new Room();
        await room.participant.do(doing());
        room.fails.set("take back", new Error("locked"));
        for (let attempt = 0; attempt < 200; attempt += 1) await room.participant.undo(undoing([step()], { id: `undo-${attempt}` }));
        expect(Math.max(...room.sent.map(({ number }) => number))).toBe(98);
        room.fails.clear();
        await room.participant.undo(undoing([step()], { id: "the last" }));
        expect(room.sent.at(-1)).toMatchObject({ says: "undone", number: 99 });
        for (let attempt = 0; attempt < 3; attempt += 1) await room.participant.undo(undoing([step()], { id: `after-${attempt}` }));
        expect(Math.max(...room.sent.map(({ number }) => number))).toBe(99);
    });

    it("never run out of numbers after the end of the story either", async () => {
        const room = new Room();
        await room.participant.do(doing());
        for (let attempt = 0; attempt < 200; attempt += 1) await room.participant.undo(undoing([step()], { id: `undo-${attempt}` }));
        expect(Math.max(...room.sent.map(({ number }) => number))).toBe(99);
    });

    it.each([true, false])("about what nobody can tell are made once (heard: %s)", async (heard) => {
        const room = new Room();
        room.fails.set("made", new Error("no answer"));
        await room.participant.do(doing());
        room.fails.clear();
        for (let time = 0; time < 3; time += 1) {
            if (heard) await room.participant.heard([{ step: "lamp", said: 1 }]);
            await room.participant.connected("A");
        }
        expect(numbers(room.sent)).toEqual(Array.from({ length: heard ? 1 : 4 }, () => ["grant-1", 1, "unsure"]));
    });

    it.each([0, 7])("go on counting after a death (from %i)", async (said) => {
        const room = afterADeath({ made: true }, { ...BEGUN, said });
        await room.participant.connected("A");
        expect(numbers(room.sent)).toEqual([["grant-1", said + 1, "unsure"]]);
    });

    // The report could not be written down, for example, and then the change was kept for good.
    it.each(["done", ...CLOSED] as const)("are not made up for a %s step of which nothing was ever said", async (phase) => {
        const room = afterADeath({ made: true }, { ...BEGUN, phase });
        await room.participant.connected("A");
        await room.participant.do(doing());
        expect([room.sent, room.troubles, room.phase()]).toEqual([[], [], phase]);
        // Whoever wants it back gets an answer all the same.
        await room.participant.undo(undoing());
        expect([room.sent.map(({ to }) => to), room.troubles]).toEqual([["undo-1"], []]);
    });

    it("about a step nobody remembers read the same to the letter, before and after forgetting it", async () => {
        const room = new Room();
        await room.participant.undo(undoing());
        await room.participant.undo(undoing());
        room.wall = END;
        await room.participant.heard([]);
        expect(room.phase()).toBeUndefined();
        await room.participant.undo(undoing());
        await room.participant.undo(undoing([step()], { id: "undo-2" }));
        const [first, ...others] = room.sent;
        expect(first).toMatchObject({ says: "nothing", number: 100, since: null });
        expect(others).toEqual([first, first, { ...first, to: "undo-2" }]);
    });

    it("say nothing about another permission, which could turn out wrong once the first is forgotten", async () => {
        const room = new Room();
        await room.participant.do(doing());
        const other = step("lamp", { grant: "grant-9", ends: 2 * END });
        for (const stranger of [{ ...step(), digest: "digest-9" }, other]) {
            await room.participant.do(doing([stranger], { at: 5 }));
            await room.participant.undo(undoing([stranger], { id: "undo-9", at: 6 }));
        }
        expect([room.says(), room.phase(), room.things.size, room.troubles]).toEqual([["made"], "done", 1, []]);
        await room.participant.undo(undoing([step()], { at: 7 }));
        room.wall = END;
        await room.participant.connected("A");
        // The step is free again, and a permission that was never used can be.
        await room.participant.do(doing([other], { at: 8 }));
        await room.participant.do(doing([other], { at: 8 }));
        expect([room.says(), room.made]).toEqual([["undone", "undone", "made", "made"], 2]);
    });
});

describe("what somebody uses", () => {
    it.each([
        ["goes if the person asks", true, 0, "undone"],
        ["goes if they have asked within ten minutes", true, WORD_HOLDS_MS - 1, "undone"],
        ["stays if they have asked before that", true, WORD_HOLDS_MS, "left"],
        ["stays if the clock was set back since, and nobody can tell", true, -1, "left"],
        ["stays if nobody asks", false, 0, "left"],
    ] as const)("%s", async (_, asked, ago, says) => {
        const room = new Room();
        await room.participant.do(doing());
        room.things.set("lamp 0", "in use");
        room.wall = 5_000 + ago;
        await room.participant.undo(undoing([step()], { asked, since: 5_000 }));
        expect([room.says(), room.things.size]).toEqual([["made", says], says === "left" ? 1 : 0]);
    });

    it("is not what nobody uses, and that goes however old the word is", async () => {
        const room = new Room();
        await room.participant.do(doing());
        room.wall = 9 * WORD_HOLDS_MS;
        await room.participant.undo(undoing());
        expect([room.says(), room.things.size]).toEqual([["made", "undone"], 0]);
    });

    it("stays left, and that is what it says", async () => {
        const room = new Room();
        await room.participant.do(doing());
        room.things.set("lamp 0", "changed");
        await room.participant.undo(undoing());
        await room.participant.undo(undoing([step()], { id: "undo-2" }));
        expect(room.sent.at(-1)?.detail).toBe("It was left as it is");
        expect([room.says(), room.things.size]).toEqual([["made", "left", "left"], 1]);
    });

    it("stays once it is kept for good", async () => {
        const room = new Room();
        await room.participant.do(doing());
        await room.participant.release(["lamp", "something else"]);
        await room.participant.undo(undoing());
        expect([room.says(), room.things.size]).toEqual([["made", "left"], 1]);
    });

    it.each(["changed by somebody else", "kept for good"])("never says that it was nothing, once it is %s", async (how) => {
        const room = new Room();
        await room.participant.do(doing());
        if (how === "kept for good") {
            await room.participant.release(["lamp"]);
        } else {
            room.things.set("lamp 0", "changed");
            await room.participant.undo(undoing());
            await room.participant.heard([{ step: "lamp", said: 2 }]);
        }
        room.says();
        // Its permission is over, and everybody has heard how it ended.
        for (const [wall, id] of [[END, "undo-1"], [END, "undo-2"], [END + LETS_GO - 1, "undo-3"]] as const) {
            room.wall = wall;
            await room.participant.connected("A");
            await room.participant.undo(undoing([step()], { id, at: 4 }));
            const [{ number = 0 } = {}] = room.sent;
            expect(room.says()).toEqual(["left"]);
            await room.participant.heard([{ step: "lamp", said: number }]);
        }
        room.wall = END + LETS_GO;
        await room.participant.connected("A");
        expect([room.journal.all(), [...room.things.keys()]]).toEqual([[], ["lamp 0"]]);
    });

    it("was a moment ago, or was not", () => {
        expect([sameMoment(5, 5), sameMoment(5, 10_004)]).toEqual([true, true]);
        expect([sameMoment(5, 10_005), sameMoment(5, 4), sameMoment(undefined, 5)]).toEqual([false, false, false]);
    });

    it("was asked for within ten minutes, or was not", () => {
        expect([wordHolds(5, 5), wordHolds(5, 600_004)]).toEqual([true, true]);
        expect([wordHolds(5, 600_005), wordHolds(5, 4)]).toEqual([false, false]);
    });
});

/** Since its permission has ended, nobody has said that it is kept, for as long as anybody could still ask for it. */
const LONG_AGO = END + LETS_GO;

describe("what nobody can ask for any more", () => {
    const chair = (ends = LONG_AGO + END) => doing([step("chair", { ends })], { at: 3 });

    it("is let go, and said to be left", async () => {
        const room = new Room();
        await room.participant.do(doing());
        await room.participant.heard([{ step: "lamp", said: 1 }]);
        room.wall = LONG_AGO + 1;
        await room.participant.do(chair());
        // How to undo it is nobody's business any more.
        expect(room.journal.get("lamp")).toMatchObject({ phase: "left", inverse: {}, word: null, heard: true });
        room.says();
        for (const id of ["undo-1", "undo-2"]) {
            await room.participant.undo(undoing([step()], { id, at: 4 }));
            await room.participant.heard([{ step: "lamp", said: room.sent.at(-1)?.number ?? 0 }]);
        }
        // That there was nothing would be a lie, and nobody has taken it away.
        expect(room.sent.map(({ says, number, detail }) => [says, number, detail])).toEqual([
            ["left", 2, "It was left as it is"], ["left", 3, "It was left as it is"],
        ]);
        expect([...room.things.keys()]).toEqual(["lamp 0", "chair 1"]);
        // It is known for as long again, and then it is over.
        room.wall += LETS_GO - 1;
        await room.participant.connected("A");
        expect(room.phase()).toBe("left");
        room.wall += 1;
        await room.participant.connected("A");
        expect(room.phase()).toBeUndefined();
    });

    it.each([0, LONG_AGO])("is nothing yet, as long as somebody could ask (%i ms)", async (ago) => {
        const room = new Room();
        await room.participant.do(doing());
        room.wall = ago;
        await room.participant.do(chair(ago + END));
        await room.participant.undo(undoing([step()], { at: 4 }));
        expect([room.says(), [...room.things.keys()]]).toEqual([["made", "made", "undone"], ["chair 1"]]);
    });

    it("is let go only when something is done: after a greeting comes the undo that has waited", async () => {
        const room = new Room();
        await room.participant.do(doing());
        room.wall = 2 * LONG_AGO;
        await room.participant.connected("A");
        await room.participant.heard([{ step: "lamp", said: 1 }]);
        await room.participant.undo(undoing([step("something else")], { at: 4 }));
        expect(room.phase()).toBe("done");
        await room.participant.undo(undoing([step()], { at: 5 }));
        expect([room.says().at(-1), room.things.size]).toEqual(["undone", 0]);
    });

    it("ends the story of an undo that never worked with another answer than the last obstacle", async () => {
        const room = new Room();
        await room.participant.do(doing());
        room.fails.set("take back", new Error("locked"));
        await room.participant.undo(undoing());
        room.wall = LONG_AGO + 1;
        await room.participant.do(chair());
        await room.participant.undo(undoing());
        expect(numbers(room.sent.filter((body) => body.step === "lamp"))).toEqual([["grant-1", 1, "made"], ["undo-1", 2, "stuck"], ["undo-1", 3, "left"]]);
    });

    it("may be something of which nobody could tell whether it was made", async () => {
        const room = afterADeath({ made: true });
        await room.participant.connected("A");
        room.wall = LONG_AGO + 1;
        await room.participant.do(chair());
        expect(room.phase()).toBe("left");
    });
});

describe("everything", () => {
    it("can be forgotten, and nothing is done again", async () => {
        const room = new Room();
        await room.participant.do(doing([step("lamp"), step("chair")]));
        await room.participant.undo(undoing([step("chair")]));
        await room.participant.undo(undoing([step("table")]));
        room.says();
        await room.participant.forget();
        expect([room.journal.all(), JSON.stringify(room.kept).includes("lamp")]).toEqual([[], false]);
        // The network has every one of these commands once more, and the permissions are still good.
        await room.participant.connected("A");
        for (const name of ["lamp", "chair", "table"]) await room.participant.do(doing([step(name)]));
        expect([room.says(), [...room.things.keys()]]).toEqual([[], ["lamp 0"]]);
        await room.participant.do(doing([step("sofa")], { at: 3 }));
        expect(room.says()).toEqual(["made"]);
    });

    it("can be forgotten in part, and the rest can still be undone", async () => {
        const room = new Room();
        await room.participant.do(doing([step("lamp"), step("chair")]));
        room.says();
        await room.participant.forget((entry) => entry.step === "lamp");
        expect([room.journal.all().map((entry) => entry.step), JSON.stringify(room.kept).includes("lamp")]).toEqual([["chair"], false]);
        await room.participant.connected("A");
        expect(room.says(), "nobody has said yet that they know of the chair").toEqual(["made"]);
        await room.participant.do(doing([step("lamp")]));
        expect([room.says(), room.things.size]).toEqual([[], 2]);
        await room.participant.undo(undoing([step("chair")]));
        expect([room.says(), [...room.things.keys()]]).toEqual([["undone"], ["lamp 0"]]);
    });

    it("is forgotten in turn", async () => {
        const room = new Room();
        let forgetting = Promise.resolve();
        room.during.set("made", () => { forgetting = room.participant.forget(); });
        await room.participant.do(doing());
        await forgetting;
        expect([room.says(), room.journal.all(), room.troubles]).toEqual([["made"], [], []]);
    });

    it("is still known if it cannot be forgotten, and whoever asked for it is told", async () => {
        const room = new Room();
        await room.participant.do(doing());
        room.full = true;
        await expect(room.participant.forget()).rejects.toThrow("disk full");
        expect([room.phase(), room.troubles]).toEqual(["done", []]);
        room.full = false;
        await room.participant.forget();
        room.visited = [];
        await room.participant.forget();
        expect([room.journal.all(), room.visited]).toEqual([[], []]);
    });
});

describe("what is over", () => {
    it("is forgotten even if nobody ever answers", async () => {
        const room = new Room();
        await room.participant.do(doing());
        await room.participant.undo(undoing());
        room.wall = END;
        await room.participant.connected("A");
        expect([room.says().at(-1), room.journal.all()]).toEqual(["undone", []]);
    });

    it.each(["refused", "undone", "undone before it came"])("does not pile up on one long connection (%s)", async (what) => {
        const room = new Room();
        room.closed = what === "refused" ? PAUSED : null;
        let longest = 0;
        for (let number = 0; number < 100; number += 1) {
            room.wall = 1_000 * number;
            const one = step(`step-${number}`, { grant: `grant-${number}`, ends: room.wall + 500 });
            if (what !== "undone before it came") await room.participant.do(doing([one], { at: 2 * number }));
            if (what !== "refused") await room.participant.undo(undoing([one], { id: `undo-${number}`, at: 2 * number + 1 }));
            // The latest report is still there, in case it got lost.
            expect(room.journal.unheard().at(-1)?.step).toBe(one.step);
            longest = Math.max(longest, room.journal.all().length);
        }
        expect([longest, room.things.size]).toEqual([1, 0]);
    });

    it("includes what nobody could tell, once it is let go", async () => {
        const room = new Room();
        room.fails.set("made", new Error("no answer"));
        await room.participant.do(doing());
        await room.participant.heard([{ step: "lamp", said: 1 }]);
        room.wall = END;
        await room.participant.release(["lamp"]);
        expect(room.phase()).toBe("left");
        room.wall = END + LETS_GO;
        await room.participant.connected("A");
        expect(room.journal.all()).toEqual([]);
    });

    it("is not told by the clock, which may have been wrong", async () => {
        const ahead = 3_600_000, room = new Room();
        room.wall = ahead;
        const wrong = step("lamp", { ends: ahead + END });
        await room.participant.do(doing([wrong]));
        await room.participant.undo(undoing([wrong]));
        room.wall = ahead + END;
        await room.participant.connected("A");
        expect([room.says(), room.journal.all()]).toEqual([["made", "undone", "undone"], []]);
        // The clock is set right, and everything goes on as if nothing had been.
        room.wall = 0;
        for (let number = 0; number < 3; number += 1) {
            const chair = step(`chair-${number}`, { grant: `grant-${number}`, ends: room.wall + END });
            await room.participant.do(doing([chair], { at: 3 + number }));
            expect(room.says()).toEqual(["made"]);
            room.wall += 60_000;
        }
        // What was forgotten is over, although by the clock it is good for an hour.
        await room.participant.do(doing([wrong]));
        expect([room.says(), room.made]).toEqual([[], 4]);
    });

    it("is over also if its coordinator was not met yet", async () => {
        const room = new Room();
        room.wall = END;
        await room.participant.undo(undoing([step()], { by: "B", at: 5 }));
        await room.participant.heard([{ step: "lamp", said: 100 }]);
        expect([room.says(), room.journal.all()]).toEqual([["nothing"], []]);
        room.wall = END - 10;
        await room.participant.connected("B");
        await room.participant.do(doing([step()], { by: "B", at: 4 }));
        expect([room.says(), room.things.size]).toEqual([[], 0]);
    });

    it("is not brought back by an old greeting", async () => {
        const room = new Room();
        await room.participant.do(doing());
        await room.participant.undo(undoing());
        room.wall = END;
        for (const epoch of ["A", "B", "A"]) await room.participant.connected(epoch);
        room.wall = 0;
        room.says();
        await room.participant.do(doing());
        expect([room.says(), room.made]).toEqual([[], 1]);
    });
});

describe("a command", () => {
    it("is obeyed only if it comes from the coordinator that speaks", async () => {
        const room = new Room();
        await room.participant.do(doing([step()], { by: "B" }));
        await room.participant.connected("B");
        await room.participant.do(doing([step()], { by: "A" }));
        expect([room.says(), room.made]).toEqual([[], 0]);
        await room.participant.do(doing([step()], { by: "B" }));
        expect(room.says()).toEqual(["made"]);
    });

    it("is obeyed although the greeting could not be written down", async () => {
        const room = new Room();
        room.full = true;
        await room.participant.connected("B");
        expect([room.troubles, room.journal.epoch]).toEqual([["disk full"], "A"]);
        room.full = false;
        await room.participant.do(doing([step()], { by: "B" }));
        expect([room.says(), room.journal.epoch]).toEqual([["made"], "B"]);
    });

    it("is obeyed by a participant that starts again, before anybody says hello", async () => {
        const room = new Room();
        room.wake();
        await room.participant.do(doing());
        expect(room.says()).toEqual(["made"]);
    });

    it("is refused for good once it was refused", async () => {
        const room = new Room();
        room.closed = PAUSED;
        await room.participant.do(doing());
        room.closed = null;
        await room.participant.do(doing());
        expect([room.says(), room.made]).toEqual([["refused", "refused"], 0]);
        await room.participant.undo(undoing());
        expect([room.says(), room.phase()]).toEqual([["nothing"], "failed"]);
    });

    it("is not carried out if its permission ends while looking", async () => {
        const room = new Room();
        room.during.set("prepare", () => { room.wall = END; });
        await room.participant.do(doing());
        expect([room.made, room.says(), room.journal.all()]).toEqual([0, [], []]);
    });

    it.each(["before it came", "while looking"])("whose permission has ended %s is not good again if the clock is set back", async (when) => {
        const room = new Room();
        if (when === "before it came") room.wall = END;
        else room.during.set("prepare", () => { room.wall = END; });
        await room.participant.do(doing());
        room.wall = 0;
        await room.participant.do(doing());
        expect([room.made, room.says()]).toEqual([0, []]);
        await room.participant.do(doing([step("chair")], { at: 2 }));
        expect(room.says()).toEqual(["made"]);
    });

    it.each(["prepare", "made", "written", "send"])("that arrives in the middle of another waits its turn (%s)", async (where) => {
        const room = new Room();
        room.during.set(where, () => { void room.participant.undo(undoing()); });
        await room.participant.do(doing());
        await room.participant.heard([]);
        expect([room.says(), room.things.size, room.troubles]).toEqual([["made", "undone"], 0, []]);
    });
});

describe("what stands", () => {
    it("can be known better by and by", async () => {
        const room = new Room(), seen: unknown[] = [];
        await room.participant.do(doing([step("lamp"), step("chair")]));
        await room.participant.undo(undoing([step("chair")]));
        await room.participant.learn((inverse) => {
            seen.push(inverse.mark);
            return { ...inverse, corner: "left" };
        });
        expect([seen, room.journal.get("lamp")?.inverse]).toEqual([["lamp 0"], { mark: "lamp 0", seen: true, corner: "left" }]);
        const { kept } = room;
        await room.participant.learn(async () => null);
        await room.participant.learn((inverse) => ({ ...inverse, corner: "x".repeat(20_000) }));
        expect([room.kept, room.phase(), room.troubles]).toEqual([kept, "done", []]);
    });
});

describe("how much is remembered", () => {
    const named = limits.cases.map((one) => [one.times, JSON.stringify(one.letter), one] as const);

    it.each(named)("is as much as elsewhere: %i times %s", async (_, __, { letter, times, fits }) => {
        const room = new Room();
        let made = 0;
        room.effects.prepare = async () => ({ kind: "ready", inverse: { mark: letter.repeat(times) } });
        room.effects.make = async () => { made += 1; return { kind: "made", detail: "There", seen: null }; };
        await room.participant.do(doing());
        const [says, code] = fits ? ["made", ""] : ["refused", "inverse_too_large"];
        expect([room.sent.at(-1), made]).toMatchObject([{ says, code }, fits ? 1 : 0]);
    });

    it("does not grow while the change is being made", async () => {
        const room = new Room(), { make } = room.effects;
        room.effects.make = async (act, inverse, amend) => {
            const made = await make(act, inverse, amend);
            await amend({ ...inverse, text: "x".repeat(20_000) });
            return made;
        };
        await room.participant.do(doing());
        // The effect hears of it, and what it had written down before is enough.
        expect(room.sent.at(-1)).toMatchObject({ says: "unsure", code: "interrupted", detail: "undoing this would take too much to remember" });
        expect(room.kept.entries[0]?.inverse).toEqual({ mark: "lamp 0", seen: true });
        await room.participant.undo(undoing());
        expect([room.sent.at(-1)?.says, room.things.size]).toEqual(["undone", 0]);
    });

    it("does not grow with what is found after a death", async () => {
        const room = afterADeath({ made: true });
        room.effects.find = async (inverse) => ({ kind: "standing", inverse: { ...inverse, text: "x".repeat(20_000) } });
        await room.participant.connected("A");
        room.fails.set("take back", new Error("locked"));
        await room.participant.undo(undoing());
        expect([room.says(), room.kept.entries[0]?.inverse]).toEqual([["unsure", "stuck"], { mark: "lamp 0" }]);
        // It is still good for undoing it.
        room.fails.clear();
        await room.participant.undo(undoing());
        expect([room.says(), room.things.size, room.troubles]).toEqual([["undone"], 0, []]);
    });
});

describe("what cannot be done", () => {
    it.each<Already | Refused>([
        { kind: "already", detail: "It is on", seen: { lamp: 1 } },
        { kind: "refused", code: "no_lamp", detail: "There is none" },
    ])("says why, and leaves nothing to undo ($kind)", async (why) => {
        const room = new Room();
        room.effects.prepare = async () => why;
        await room.participant.do(doing());
        expect([room.made, room.sent.at(-1)?.detail]).toEqual([0, why.detail]);
        await room.participant.undo(undoing());
        expect([room.says(), room.troubles]).toEqual([[why.kind, "nothing"], []]);
    });
});

describe("when something breaks", () => {
    it("an effect that fails is never mistaken for one that worked", async () => {
        const room = new Room();
        room.fails.set("prepare", new Error("no door"));
        await room.participant.do(doing([step("lamp")]));
        room.fails.clear();
        room.fails.set("made", new Error("it fell"));
        await room.participant.do(doing([step("chair")]));
        // Nobody can look either. That is an answer too.
        room.fails.clear();
        room.fails.set("find", new Error("it is dark"));
        await room.participant.undo(undoing([step("chair")]));
        expect(room.sent.map(({ says, code, detail }) => [says, code, detail])).toEqual([
            ["refused", "cannot_prepare", "no door"], ["unsure", "interrupted", "it fell"], ["stuck", "cannot_tell", "it is dark"],
        ]);
        room.fails.clear();
        await room.participant.undo(undoing([step("chair")]));
        expect([room.sent.at(-1)?.says, room.things.size]).toEqual(["undone", 0]);
    });

    it.each([["no door", "no door"], [new TypeError(""), "TypeError"]])("an error need not be one, or have a text (%s)", async (error, detail) => {
        const room = new Room();
        room.effects.prepare = () => Promise.reject(error);
        await room.participant.do(doing());
        expect(room.sent.at(-1)?.detail).toBe(detail);
    });

    it("what was tried in vain is over", async () => {
        const room = new Room();
        room.effects.make = async () => ({ kind: "unmade", code: "no_room", detail: "There is no room" });
        await room.participant.do(doing());
        expect([room.says(), room.phase()]).toEqual([["unmade"], "failed"]);
        room.wall = END;
        await room.participant.connected("A");
        expect(room.journal.all()).toEqual([]);
    });

    it("what was never made is not said to be gone", async () => {
        const room = new Room();
        room.fails.set("make", new Error("it slipped"));
        await room.participant.do(doing());
        for (const id of ["undo-1", "undo-2"]) await room.participant.undo(undoing([step()], { id }));
        expect(room.sent.at(-1)?.detail).toBe("Nothing of it is there");
        expect([room.says(), room.phase()]).toEqual([["unsure", "nothing", "nothing"], "failed"]);
    });

    it("a full disk promises nothing", async () => {
        const room = new Room();
        room.full = true;
        await room.participant.do(doing());
        await room.participant.undo(undoing());
        expect([room.made, room.says(), room.troubles]).toEqual([0, [], ["disk full", "disk full"]]);
        room.full = false;
        await room.participant.do(doing());
        expect(room.says()).toEqual(["made"]);
    });

    it("what was made before the disk was full is found later", async () => {
        const room = new Room();
        room.during.set("made", () => { room.full = true; });
        await room.participant.do(doing());
        expect([room.says(), room.things.size]).toEqual([[], 1]);
        room.full = false;
        await room.participant.do(doing());
        expect([room.says(), room.made]).toEqual([["unsure"], 1]);
    });

    it("lost memory is no reason to claim that nothing was there", async () => {
        const room = new Room();
        await room.participant.do(doing());
        room.kept = { ...NOTHING_KEPT, forgotten: END, damaged: true };
        room.says();
        for (const id of ["undo-1", "undo-1", "undo-2", "undo-2"]) {
            room.wake();
            await room.participant.connected("A");
            await room.participant.do(doing());
            await room.participant.undo(undoing([step()], { id }));
            expect(room.sent.at(-1)).toMatchObject({ to: id, says: "stuck", code: "memory_lost", number: 1, since: null });
        }
        expect([new Set(room.says()), room.things.size, room.phase()]).toEqual([new Set(["stuck"]), 1, "lost"]);
    });

    it("what is remembered is known although something else was lost", async () => {
        const room = new Room();
        await room.participant.undo(undoing());
        room.kept = { ...room.kept, damaged: true };
        room.wake();
        await room.participant.undo(undoing([step()], { id: "undo-2" }));
        expect(room.says()).toEqual(["nothing", "nothing"]);
    });

    it("a guess is never taken for an answer that was given before", async () => {
        const room = afterADeath({ made: true });
        room.fails.set("find", new Error("it is dark"));
        await room.participant.undo(undoing());
        room.kept = { ...NOTHING_KEPT, epoch: "A", forgotten: END, damaged: true };
        room.wake();
        await room.participant.undo(undoing());
        expect(room.sent.map(({ code, number }) => [code, number])).toEqual([["cannot_tell", 2], ["memory_lost", 1]]);
    });

    it("a log that fails does not stop the line", async () => {
        const room = new Room();
        room.troubles.push = () => { throw new Error("the log is full"); };
        room.full = true;
        await room.participant.do(doing()).catch(() => undefined);
        room.full = false;
        await room.participant.do(doing());
        expect(room.says()).toEqual(["made"]);
    });
});
