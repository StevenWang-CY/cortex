import { describe, expect, it } from "vitest";
import type { Entry } from "@countermand/journal";
import { type Outcome, type Report, WORD_HOLDS_MS } from "@countermand/participant";
import {
    canonicalJson, type Self, sha256Hex, suggestionOf, verifyActionManifest, verifyApplyCommand, verifyRestoreCommand,
} from "@shared/wire/manifest";
import { batchOf, confirmed, LET_GO_AFTER_MS, readDo, readUndo, released, turnedDown, wordReceipt } from "@shared/wire/receipts";
import stories from "../../../../contracts/participant/browser.json";
import times from "../../../../contracts/participant/times.json";

type Fields = Record<string, unknown>;
interface Command extends Fields { manifest: Fields; authorization: Fields; actions: Fields[] }

const NOW = stories.wall;
const SELF: Self = { executor: "browser", boot: "11111111-1111-4111-8111-111111111111", instance: stories.instance };
const doCommand = (): Command => structuredClone(stories.frames.do.payload) as unknown as Command;
const undoCommand = (): Fields & { actions: Fields[] } => structuredClone(stories.frames.undo.payload);

function firstOf<T>([one]: readonly T[]): T {
    if (one === undefined) throw new Error("the list is empty");
    return one;
}

/** Give it a life that begins now, or some time ago, and lasts so long. */
function lasting(of: Fields, lasts: number, ago = 0): void {
    const began = "created_at_unix_ms" in of ? "created_at_unix_ms" : "issued_at_unix_ms";
    Object.assign(of, { [began]: NOW - ago, ttl_ms: lasts, expires_at_unix_ms: NOW - ago + lasts });
}

/** Change what the manifest says, and give it the digest that belongs to that. */
async function rewritten(change: (body: { intervention_id: string; schema_version: string; actions: Fields[] }) => void): Promise<Command> {
    const command = doCommand();
    const body = JSON.parse(String(command.manifest.canonical_json)) as Parameters<typeof change>[0];
    change(body);
    command.manifest.canonical_json = canonicalJson(body);
    command.manifest.action_count = body.actions.length;
    command.manifest.manifest_sha256 = command.authorization.manifest_sha256 = await sha256Hex(canonicalJson(body));
    command.actions = body.actions;
    return command;
}

describe("a command to do something", () => {
    it("is read as what was approved", async () => {
        const { place, revision, letGoAfter, steps } = await readDo(doCommand(), SELF, NOW);
        expect([place, revision]).toEqual([{ epoch: stories.coordinators.A, at: 15_000_000_000 }, 5]);
        expect(letGoAfter).toBe(times.let_go_after_ms);
        expect(steps).toMatchObject([{ step: "iv-1:act-1", grant: "grant-1", ends: NOW + 30_000 }]);
        expect(suggestionOf(firstOf(steps).act).target).toBe("https://example.com/reference");
    });

    it.each<[string, (command: Command) => void, string]>([
        ["is nothing", (command) => { command.authorization = [] as unknown as Fields; }, "malformed"],
        ["has another text than its digest", ({ manifest }) => { manifest.canonical_json = String(manifest.canonical_json).replace("example", "exomple"); }, "digest mismatch"],
        ["has no digest", ({ manifest }) => { manifest.manifest_sha256 = "?"; }, "digest is missing"],
        ["is written in another way", ({ manifest }) => { manifest.canonical_json = ` ${String(manifest.canonical_json)}`; }, "digest mismatch"],
        ["has another version", ({ manifest }) => { manifest.schema_version = "2"; }, "version"],
        ["is about another suggestion", ({ manifest }) => { manifest.intervention_id = "iv-9"; }, "intervention mismatch"],
        ["is about a suggestion whose name divides like a step", ({ manifest }) => { manifest.intervention_id = "iv:1"; }, "identity"],
        ["is about a suggestion without a name", ({ manifest }) => { manifest.intervention_id = 1; }, "identity"],
        ["is offered by nobody", ({ manifest }) => { manifest.boot_id = "the daemon"; }, "identity"],
        ["counts wrong", ({ manifest }) => { manifest.action_count = 2; }, "count"],
        ["is too old", ({ manifest }) => { lasting(manifest, 300_000, 300_000); }, "manifest expired"],
        ["lasts longer than allowed", ({ manifest }) => { lasting(manifest, 3_600_001); }, "manifest expired"],
        ["was offered at half a moment", ({ manifest }) => { lasting(manifest, 300_000, 0.5); }, "manifest expired"],
        ["lasts longer than it says", ({ authorization }) => { authorization.ttl_ms = 29_999; }, "authorization expired"],
        ["lasts no time at all", ({ authorization }) => { lasting(authorization, 0); }, "authorization expired"],
        ["was granted for too long", ({ manifest, authorization }) => { lasting(manifest, 600_000); lasting(authorization, 300_001); }, "authorization expired"],
        ["outlives its manifest", ({ authorization }) => { lasting(authorization, 299_500); }, "authorization expired"],
        ["was granted before it was offered", ({ authorization }) => { authorization.issued_at_mono_ns = 0; }, "authorization expired"],
        ["is granted for another manifest", ({ authorization }) => { authorization.manifest_sha256 = "0".repeat(64); }, "does not match"],
        ["is granted for another suggestion", ({ authorization }) => { authorization.intervention_id = "iv-9"; }, "does not match"],
        ["is granted by another process", ({ authorization }) => { authorization.boot_id = SELF.boot; }, "does not match"],
        ["is granted by nobody in particular", ({ authorization }) => { authorization.source_surface = "somebody"; }, "no person"],
        ["is granted by the daemon itself", ({ authorization }) => { authorization.source_surface = "daemon"; }, "no person"],
        ["claims that nobody had to agree", ({ authorization }) => { authorization.authorization_kind = "research_autonomous"; }, "no person"],
        ["has no name", ({ authorization }) => { authorization.authorization_id = ""; }, "identity"],
        ["answers no request", ({ authorization }) => { delete authorization.authorization_request_id; }, "identity"],
        ["is not worth keeping secret", ({ authorization }) => { authorization.nonce = "n".repeat(31); }, "identity"],
        ["has too long a secret", ({ authorization }) => { authorization.nonce = "n".repeat(65); }, "identity"],
        ["names no consent", ({ authorization }) => { authorization.consent_revision = -1; }, "identity"],
        ["names half a consent", ({ authorization }) => { authorization.consent_revision = 1.5; }, "identity"],
        ["names more steps than it brings", ({ authorization }) => { authorization.authorized_action_ids = ["act-1", "act-2"]; }, "action set differs"],
        ["names its steps twice", ({ authorization }) => { authorization.authorized_action_ids = ["act-1", "act-1"]; }, "not canonical"],
        ["names no list of steps", ({ authorization }) => { authorization.authorized_action_ids = "act-1"; }, "not canonical"],
        ["brings no steps", (command) => { command.actions = []; }, "action set differs"],
        ["neither names nor brings a step", (command) => { command.actions = []; command.authorization.authorized_action_ids = []; }, "no browser capability"],
        ["brings another step than it shows", ({ actions }) => { firstOf(actions).required_consent_level = 0; }, "differs from immutable manifest"],
        ["brings a step for somebody else", (command) => { command.actions = [{ ...command.actions[0], executor: "editor" }]; }, "not locally supported"],
    ])("is refused if it %s", async (_, spoil, why) => {
        const command = doCommand();
        spoil(command);
        await expect(verifyApplyCommand(command, SELF, NOW)).rejects.toThrow(why);
    });

    it.each<[string, Fields, string]>([
        ["nobody here can do", { capability: "close_tab" }, "not locally supported"],
        ["is called like a part of the language", { capability: "constructor" }, "not locally supported"],
        ["has the wrong way back", { reverse_capability: "restore_active_tab" }, "semantics"],
        ["has no way back", { reverse_capability: null }, "semantics"],
        ["claims to change nothing", { workspace_mutation: false }, "semantics"],
        ["no person has seen", { source: "system" }, "semantics"],
        ["is out of order", { ordinal: 1 }, "contiguous from zero"],
        ["has no name", { action_id: "" }, "action id"],
        ["has too long a name", { action_id: "a".repeat(129) }, "action id"],
        ["asks for more than there is to consent to", { required_consent_level: 5 }, "consent level"],
        ["asks for no kind of consent", { required_consent_level: "high" }, "consent level"],
        ["has no parameters", { parameters_json: "[]" }, "malformed"],
        ["has parameters that are not text", { parameters_json: 5 }, "missing or too long"],
        ["has too many parameters", { parameters_json: `{"a":"${"x".repeat(32_761)}"}` }, "missing or too long"],
    ])("is refused if its digest is right, but it holds a step that %s", async (_, change, why) => {
        const command = await rewritten(({ actions }) => { Object.assign(firstOf(actions), change); });
        await expect(verifyApplyCommand(command, SELF, NOW)).rejects.toThrow(why);
    });

    /** So many steps, each with a name and a place of its own. */
    const steps = (count: number, first: Fields = {}) => ({ actions }: { actions: Fields[] }): void => {
        const [one] = actions;
        actions.splice(0, 1, ...Array.from({ length: count }, (_, ordinal) =>
            ({ ...one, ordinal, action_id: `act-${ordinal}`, ...(ordinal === 0 ? first : {}) })));
    };

    it.each<[string, Parameters<typeof rewritten>[0], string]>([
        ["is about another suggestion than it says", (body) => { body.intervention_id = "iv-9"; }, "intervention mismatch"],
        ["is of another version than it says", (body) => { body.schema_version = "2"; }, "version"],
        ["has two steps of one name", steps(2, { action_id: "act-1" }), "duplicate"],
        ["has too many steps", steps(33), "count"],
    ])("is refused if its digest is right, but what it stands for %s", async (_, change, why) => {
        await expect(verifyApplyCommand(await rewritten(change), SELF, NOW)).rejects.toThrow(why);
    });

    it("may go to every limit at once", async () => {
        const command = await rewritten(steps(32, {
            action_id: "a".repeat(128), required_consent_level: 4, parameters_json: `{"a":"${"x".repeat(32_760)}"}`,
        }));
        const { manifest, authorization, actions } = command;
        lasting(manifest, 3_600_000, 3_300_000);
        lasting(authorization, 300_000);
        Object.assign(authorization, {
            nonce: "n".repeat(64), authorization_request_id: "r", consent_revision: 0,
            authorized_action_ids: actions.map((action) => String(action.action_id)).sort(),
        });
        expect((await verifyApplyCommand(command, SELF, NOW)).ownActions).toHaveLength(32);
        // The manifest and the permission end in the same moment.
        await expect(verifyActionManifest(manifest, NOW + 299_999)).resolves.toBeDefined();
        await expect(verifyActionManifest(manifest, NOW + 300_000)).rejects.toThrow("manifest expired");
    });

    it("counts however long the Mac has been on", async () => {
        const command = doCommand();
        // Half a year in nanoseconds is more than a whole number can be here.
        const at = 15_768_000_000_000_001;
        command.manifest.created_at_mono_ns = command.authorization.issued_at_mono_ns = at;
        expect(Number.isSafeInteger(at)).toBe(false);
        expect((await readDo(command, SELF, NOW)).place.at).toBe(at);
        for (const reading of [-1, Number.NaN, Number.POSITIVE_INFINITY, String(at), null]) {
            command.authorization.issued_at_mono_ns = reading;
            await expect(readDo(command, SELF, NOW), String(reading)).rejects.toThrow("authorization expired");
        }
    });

    it("ends at the exact moment it says", async () => {
        await expect(verifyApplyCommand(doCommand(), SELF, NOW + 29_999)).resolves.toBeDefined();
        await expect(verifyApplyCommand(doCommand(), SELF, NOW + 30_000)).rejects.toThrow("authorization expired");
    });

    it.each(["browser", "vscode", "desktop", "http"])("counts for the suggestion, whoever pressed the button (%s)", async (surface) => {
        const command = doCommand();
        Object.assign(command.authorization, { source_surface: surface, source_client_id: "somebody_else_0001" });
        await expect(verifyApplyCommand(command, SELF, NOW)).resolves.toBeDefined();
    });

    it("is for the kind of client that can do it", async () => {
        await expect(verifyApplyCommand(doCommand(), { ...SELF, executor: "editor" }, NOW)).rejects.toThrow("no editor capability");
    });

    it("may hold numbers that the two languages write differently", async () => {
        const command = await rewritten(({ actions }) => { firstOf(actions).parameters_json = '{"threshold":1e-07}'; });
        const { ownActions } = await verifyApplyCommand(command, SELF, NOW);
        expect(() => suggestionOf(firstOf(ownActions))).toThrow("suggested action");
    });

    it("stands for the suggestion it names, or for none", async () => {
        const { ownActions } = await verifyApplyCommand(doCommand(), SELF, NOW);
        for (const other of [{ action_id: "act-9" }, { capability: "search_error" }] as const) {
            expect(() => suggestionOf({ ...firstOf(ownActions), ...other })).toThrow("not the one that was suggested");
        }
    });

    describe("to search the web", () => {
        const searchFor = async (target: unknown): Promise<ReturnType<typeof suggestionOf>> => {
            const command = await rewritten(({ actions }) => {
                const suggested = { action_id: "act-1", action_type: "search_error", target };
                Object.assign(firstOf(actions), { capability: "search_error", parameters_json: canonicalJson({ suggested_action: suggested }) });
            });
            return suggestionOf(firstOf((await verifyApplyCommand(command, SELF, NOW)).ownActions));
        };

        it.each(stories.searches.filter(({ good }) => good))("looks for $words", async ({ words }) => {
            expect((await searchFor(words)).target).toBe(words);
        });

        it.each([...stories.searches.filter(({ good }) => !good).map(({ words }) => words), 5, null, undefined])("does not look for %j", async (words) => {
            await expect(searchFor(words)).rejects.toThrow();
        });
    });
});

describe("a command to take something back", () => {
    const stepsToUndo = (count: number): Fields[] =>
        Array.from({ length: count }, (_, n) => ({ ...undoCommand().actions[0], action_id: `act-${n}` }));

    it("may name as many steps as a command to do", () => {
        expect(readUndo({ ...undoCommand(), actions: stepsToUndo(32) }, SELF).steps).toHaveLength(32);
    });

    it("names the step and who wants it", () => {
        expect(readUndo(undoCommand(), SELF)).toEqual({
            id: "undo-1", why: "user_undo", asked: true, since: NOW + 5_000,
            place: { epoch: stories.coordinators.A, at: 20_000_000_000 },
            // It was asked for after five seconds. A permission given before that is over five minutes later.
            steps: [{ step: "iv-1:act-1", grant: "grant-1", digest: stories.frames.undo.payload.manifest_sha256, ends: NOW + 5_000 + 300_000 }],
        });
        for (const [reason, asked] of [["emergency_restore", true], ["dismissed", false], ["startup_recovery", false]] as const) {
            expect(readUndo({ ...undoCommand(), reason }, SELF).asked).toBe(asked);
        }
    });

    it.each([0, 15_768_000_000_000_001])("counts however long the Mac has been on (%i ns)", (at) => {
        expect(readUndo({ ...undoCommand(), requested_at_mono_ns: at }, SELF).place.at).toBe(at);
    });

    it("may say anything about how to undo it, because nobody reads that", () => {
        const command = undoCommand();
        firstOf(command.actions).inverse_payload_json = "not even JSON";
        expect(readUndo(command, SELF).steps).toHaveLength(1);
    });

    it.each<[string, (command: Fields & { actions: Fields[] }) => void, string]>([
        ["has no name", (command) => { delete command.restore_id; }, "identity"],
        ["is about a suggestion whose name divides like a step", (command) => { command.intervention_id = "iv:1"; }, "identity"],
        ["does not say who asks", (command) => { command.boot_id = "the daemon"; }, "identity"],
        ["does not say in which order it was asked", (command) => { delete command.requested_at_mono_ns; }, "identity"],
        ["was asked before the beginning", (command) => { command.requested_at_mono_ns = -1; }, "identity"],
        ["does not say when it was asked", (command) => { delete command.requested_at_unix_ms; }, "identity"],
        ["does not say what was approved", (command) => { command.manifest_sha256 = "?"; }, "identity"],
        ["has a reason nobody knows", (command) => { command.reason = "for fun"; }, "restore reason is invalid"],
        ["names no steps", (command) => { command.actions = []; }, "missing"],
        ["names too many steps", (command) => { command.actions = stepsToUndo(33); }, "oversized"],
        ["names a step twice", (command) => { command.actions.push(firstOf(command.actions)); }, "duplicate"],
        ["names a step that has no name", (command) => { firstOf(command.actions).action_id = ""; }, "identity"],
        ["does not say whose step it was", (command) => { delete firstOf(command.actions).original_authorization_id; }, "identity"],
        ["is for another client", (command) => { firstOf(command.actions).owner_client_instance_id = "somebody_else_0001"; }, "this client instance"],
        ["is for another kind of client", (command) => { firstOf(command.actions).executor = "editor"; }, "this client instance"],
    ])("is refused if it %s", (_, spoil, why) => {
        const command = undoCommand();
        spoil(command);
        expect(() => verifyRestoreCommand(command, SELF)).toThrow(why);
    });
});

describe("a receipt", () => {
    const clock = () => ({ wall: NOW - 5, mono: 9_000_000 });
    const told = async (outcome: Outcome, more: Partial<Report> = {}): Promise<Fields> => await wordReceipt({
        to: "undo-1", why: "user_undo", step: { step: "iv-1:act:2", grant: "g", digest: "d", ends: 0 },
        outcome, number: 3, since: { wall: NOW, mono: 2_000_000 }, ...more,
    }, SELF, clock, () => "0001") as Fields;
    const good = { detail: "It is so", seen: { tab: 1 } }, bad = { code: "busy", detail: "It is not" };

    it.each<[Outcome, string, string, boolean, string | null]>([
        [{ kind: "made", ...good }, "succeeded", "{}", false, null],
        [{ kind: "already", ...good }, "already_complete", '{"noEffect":true}', false, null],
        [{ kind: "undone", ...good }, "succeeded", '{"noEffect":true}', false, "undone"],
        [{ kind: "gone", ...good }, "already_complete", '{"noEffect":true}', false, "gone"],
        [{ kind: "nothing", ...good }, "already_complete", '{"noEffect":true}', false, "nothing"],
        [{ kind: "left", ...good }, "already_complete", '{"noEffect":true}', false, "left"],
        [{ kind: "refused", ...bad }, "failed", '{"noEffect":true}', false, null],
        [{ kind: "unmade", ...bad }, "failed", '{"noEffect":true}', false, null],
        [{ kind: "unsure", ...bad }, "failed", '{"cortexEffectMayExist":true}', true, null],
        [{ kind: "stuck", ...bad }, "failed", "{}", true, null],
    ])("says of %o what the daemon has to know, and not how to undo it", async (outcome, status, inverse, retryable, disposition) => {
        const failed = "code" in outcome;
        expect(await told(outcome)).toMatchObject({
            status, inverse_payload_json: inverse, retryable, disposition,
            verification: failed ? "failed" : "verified",
            error_code: failed ? "busy" : null,
            error_message: failed ? "It is not" : null,
            after_fingerprint: failed ? null : await sha256Hex('{"tab":1}'),
        });
    });

    it("names the command, the step, the phase and the number it answers", async () => {
        expect(await told({ kind: "undone", ...good })).toMatchObject({
            receipt_id: "rcpt_0001", intervention_id: "iv-1", action_id: "act:2", authorization_id: "undo-1", phase: "restore",
            attempt: 3, idempotency_key: "undo-1:act:2:restore:3", boot_id: SELF.boot, manifest_sha256: "d",
        });
        expect((await told({ kind: "undone", ...good }, { why: "partial_compensation" })).phase).toBe("compensate");
        expect((await told({ kind: "made", ...good }, { why: null })).phase).toBe("apply");
    });

    it("does not end before it began, although the clock was set back", async () => {
        expect(await told({ kind: "made", ...good })).toMatchObject({
            started_at_unix_ms: NOW, ended_at_unix_ms: NOW, started_at_mono_ns: 2_000_000, ended_at_mono_ns: 9_000_000, duration_ms: 7,
        });
    });

    it("that nobody will remember holds no clock and no chance", async () => {
        const first = await told({ kind: "nothing", ...good }, { since: null });
        const second = await wordReceipt({
            to: "undo-1", why: "user_undo", step: { step: "iv-1:act:2", grant: "g", digest: "d", ends: 7 },
            outcome: { kind: "nothing", ...good }, number: 3, since: null,
        }, { ...SELF, boot: "another life" }, () => ({ wall: 1, mono: 1 }), () => "0002");
        expect(second).toEqual(first);
        expect(first).toMatchObject({
            started_at_unix_ms: 0, ended_at_unix_ms: 0, started_at_mono_ns: 0, ended_at_mono_ns: 0, duration_ms: 0,
            receipt_id: expect.stringMatching(/^rcpt_[0-9a-f]{32}$/) as string,
        });
    });

    it.each(stories.texts)("says no more than the daemon can take, of text %#", async ({ said, written }) => {
        const { verification_detail, error_message } = await told({ kind: "stuck", code: "busy", detail: said });
        expect([verification_detail, error_message]).toEqual([written, written]);
    });

    it("says something also if the effect does not", async () => {
        expect((await told({ kind: "undone", detail: "", seen: null })).verification_detail).toBe("undone");
    });

    it("travels alone", async () => {
        const receipt = await told({ kind: "made", ...good });
        expect(batchOf(receipt as never)).toEqual({ intervention_id: "iv-1", manifest_sha256: "d", authorization_id: "undo-1", receipts: [receipt] });
    });
});

describe("an answer", () => {
    const body = { receipt_id: "r-2", intervention_id: "iv-1", action_id: "act-1", status: "succeeded", verification_detail: "Closed again" };
    const entry: Entry = {
        step: "iv-1:act-1", grant: "g", digest: "d", ends: 0, phase: "undone", inverse: {},
        word: { to: "undo-1", says: "undone", body }, said: 3, heard: false,
    };
    const theReport = [{ step: "iv-1:act-1", said: 3 }];
    const state = (...lines: unknown[]): Fields => ({ intervention_id: "iv-1", authorization_id: "undo-1", receipt_results: lines });
    const line = { receipt_id: "r-2", action_id: "act-1", status: "succeeded", detail: "Closed again" };

    it("confirms the report it lists", () => {
        expect(confirmed(state(line), [entry])).toEqual(theReport);
        // Whatever else is in the list is about somebody else, or about nothing.
        expect(confirmed(state(null, "?", 7, {}, { ...line, receipt_id: "r-7" }, line), [entry])).toEqual(theReport);
    });

    it.each<[string, Fields, Entry]>([
        ["an earlier attempt that ended in the same way", state({ ...line, receipt_id: "r-1" }), entry],
        ["a report without a name", state({ ...line, receipt_id: undefined }), entry],
        ["nothing", { ...state(), receipt_results: "?" }, entry],
        ["something nobody can read", state(null, "?", 7), entry],
        ["what is heard already", state(line), { ...entry, heard: true }],
        ["a step nobody spoke about", state(line), { ...entry, word: null }],
        ["a report that has no name here", state({ ...line, receipt_id: undefined }), { ...entry, word: { to: "undo-1", says: "undone", body: {} } }],
    ])("about %s confirms nothing", (_, payload, about) => {
        expect(confirmed(payload, [about])).toEqual([]);
    });

    it("that turns a report down for good ends it, and one that turns it down for now does not", () => {
        expect(turnedDown({ receipt_ids: ["r-1", "r-2"], reason: "too old", final: true }, [entry])).toEqual(theReport);
        for (const other of [{ receipt_ids: ["r-2"], final: false }, { receipt_ids: ["r-2"] }, { receipt_ids: ["r-1"], final: true }, { receipt_ids: "r-2", final: true }]) {
            expect(turnedDown(other, [entry])).toEqual([]);
        }
        expect(turnedDown({ receipt_ids: ["r-2"], final: true }, [{ ...entry, heard: true }])).toEqual([]);
    });

    it("that says kept lets go of every step it is about", () => {
        const others = [{ ...entry, step: "iv-1:act-2" }, { ...entry, step: "iv-10:act-1" }, { ...entry, step: "iv-1:act-3", digest: "another" }];
        const payload = { intervention_id: "iv-1", manifest_sha256: "d", state: "kept" };
        expect(released(payload, [entry, ...others])).toEqual(["iv-1:act-1", "iv-1:act-2"]);
        expect(released({ ...payload, state: "restored" }, [entry])).toEqual([]);
    });
});

it("has the times that the contract has", () => {
    expect({ word_holds_ms: WORD_HOLDS_MS, let_go_after_ms: LET_GO_AFTER_MS }).toMatchObject({
        word_holds_ms: times.word_holds_ms, let_go_after_ms: times.let_go_after_ms,
    });
});

describe("the canonical form", () => {
    it("is the one Python writes", () => {
        const text = String(doCommand().manifest.canonical_json);
        expect(canonicalJson(JSON.parse(text))).toBe(text);
        expect(canonicalJson({ b: [1, true, null], a: { "é": "\u2028\n" } })).toBe('{"a":{"é":"\u2028\\n"},"b":[1,true,null]}');
        for (const value of [undefined, Number.NaN, { a: undefined }, () => 1]) expect(() => canonicalJson(value)).toThrow("serializable");
    });
});
