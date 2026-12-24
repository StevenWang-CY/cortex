/**
 * Cortex in the editor: the day and the suggestion in the side bar, one word in
 * the status bar, and a participant that shows a file when somebody agreed to it.
 *
 * This file only puts the parts together. Each has a file of its own.
 */
import { randomUUID } from "node:crypto";
import * as vscode from "vscode";
import type { Forgotten, MessageType } from "@shared/generated/cortex_schemas";
import type { Frame } from "@shared/wire/envelope";
import { daysIn, type Span } from "@shared/wire/forget";
import { Front, isPaused } from "@shared/wire/front";
import { Seen } from "@shared/wire/seen";
import { openApp, RELEASES } from "./app";
import { isHere, USUAL } from "./connection/address";
import { Connection } from "./connection/connection";
import { readKey } from "./connection/key";
import type { Press } from "./panel/between";
import { OPEN_VIEW, Panel, VIEW } from "./panel/panel";
import { EditorParticipant } from "./participant/participant";
import { forgetClosed, journalOf } from "./participant/window";
import type { WindowJournal } from "./participant/window-journal";
import { Presses } from "./presses";
import { Shown, type Snapshot } from "./snapshot";
import { StatusBar } from "./status-bar";
import { editorContext } from "./workspace/context";
import { LastUse } from "./workspace/front";
import { workspaceReport } from "./workspace/report";
import { Steps } from "./workspace/steps";
import { Whereabouts } from "./workspace/whereabouts";

type Route = (frame: Frame) => void;

/** Cortex takes no longer name of a program. */
const LONGEST_PROGRAM = 40;

export async function activate(extension: vscode.ExtensionContext): Promise<void> {
    const log = vscode.window.createOutputChannel("Cortex", { log: true });
    const status = new StatusBar(OPEN_VIEW);
    const shown = new Shown((snapshot) => {
        status.show(snapshot);
        panel.draw();
        line?.stands(snapshot);
    });
    let line: Line | null = null;
    const seen = new Seen((on) => line?.say("PAGE_WATCH", { page: "today", on }) ?? false);
    const panel = new Panel(
        vscode.Uri.joinPath(extension.extensionUri, "out", "panel"), () => shown.now, (press) => line?.pressed(press), (on) => seen.is(on),
    );
    const end = new AbortController();
    extension.subscriptions.push(
        log, status, shown, vscode.window.registerWebviewViewProvider(VIEW, panel),
        { dispose: () => { end.abort(); line?.close(); } },
    );

    // Whatever there is to see is there now. Which journal is ours can take a moment to find out.
    const journal = await journalOf(extension, vscode.env.sessionId, log);
    if (!end.signal.aborted) line = join(journal, extension, shown, log, () => seen.met());
}

/** The line to Cortex, with everything that hangs on it. */
interface Line {
    pressed(press: Exclude<Press, { type: "ready" }>): void;
    /** False if Cortex cannot hear it. */
    say(type: MessageType, payload: object): boolean;
    /** This is how Cortex stands now. */
    stands(snapshot: Snapshot): void;
    close(): void;
}

/** `met` is called whenever Cortex is there again. */
function join(journal: WindowJournal, extension: vscode.ExtensionContext, shown: Shown, log: vscode.LogOutputChannel, met: () => void): Line {
    const boot = randomUUID();
    const participant = new EditorParticipant({
        journal, boot,
        memory: extension.globalState,
        send: (batch) => { connection.say("INTERVENTION_RECEIPT", batch); },
        trouble: (what) => log.warn(what),
    });
    const connection = new Connection({
        self: { client_type: "vscode", client_instance_id: journal.name, program: vscode.env.appName.slice(0, LONGEST_PROGRAM) },
        boot,
        key: readKey,
        turned: (link) => {
            log.info(`Cortex is ${link}`);
            shown.turned(link);
        },
        met: (epoch) => {
            void participant.connected(epoch);
            met();
        },
        heard: (frame) => routes.get(frame.type)?.(frame),
    });
    const presses = new Presses(journal.name, (type, payload) => connection.say(type, payload));
    const lastUse = new LastUse();

    // -- what this window says unasked ------------------------------------------

    /** Cortex is there, and not paused. */
    let listens = false;
    const front = new Front((word) => connection.say("IN_FRONT", word));
    const listen = (yes: boolean): void => {
        listens = yes;
        front.listens(yes);
    };
    const whereabouts = new Whereabouts(front);
    const steps = new Steps((step) => listens && connection.say("STEP", step));

    // -- what Cortex says ------------------------------------------------------

    const routes: ReadonlyMap<string, Route> = new Map<MessageType, Route>([
        ["DAY_VIEW", ({ payload }) => shown.day(payload)],
        ["SUGGESTION_VIEW", ({ payload }) => shown.suggestion(payload)],
        ["SETTINGS_SYNC", ({ payload }) => void participant.settings(payload)],
        ["INTERVENTION_APPLY", ({ payload }) => void participant.do(payload)],
        ["INTERVENTION_RESTORE", ({ payload }) => void participant.undo(payload)],
        ["INTERVENTION_TRANSACTION_STATE", ({ payload }) => void participant.state(payload)],
        ["INTERVENTION_RECEIPT_REJECTED", ({ payload }) => void participant.rejected(payload)],
        ["CONTEXT_REQUEST", (frame) => void answer(frame, "CONTEXT_RESPONSE", async () => ({ ...await editorContext(), used_at_unix_ms: lastUse.at }))],
        ["WORKSPACE_REPORT", (frame) => void answer(frame, "WORKSPACE_REPORT", workspaceReport)],
        ["FORGET_EVERYTHING", (frame) => void answer(frame, "FORGET_EVERYTHING", () => forget(null))],
        ["FORGET_DAYS", (frame) => void answer(frame, "FORGET_DAYS", async () => forget(daysIn(frame.payload)))],
    ]);

    /** Cortex waits for an answer, so there is one also if nothing could be found out. */
    async function answer({ correlation }: Frame, type: MessageType, find: () => Promise<object>): Promise<void> {
        const found = await find().catch((error: unknown) => {
            log.warn(`${type}: ${String(error)}`);
            return {};
        });
        connection.say(type, found, correlation);
    }

    /**
     * Everything about the person, or what is from some days, also in windows that are closed. Which window this is, and
     * what Cortex may do here, stays.
     */
    async function forget(days: readonly Span[] | null): Promise<Forgotten> {
        const parts = await Promise.allSettled([participant.forget(days), forgetClosed(extension, journal.name, days)]);
        log.clear();
        for (const part of parts) if (part.status === "rejected") log.error(`Not everything could be erased: ${String(part.reason)}`);
        // Cortex has forgotten what is in front here, so it is told again as soon as it listens.
        listen(false);
        connection.again();
        shown.turned("up");
        return { forgotten: parts.every(({ status }) => status === "fulfilled") };
    }

    // -- the app itself --------------------------------------------------------

    /** Whatever helps: get the app, start it, or bring its window forward. */
    async function app(): Promise<void> {
        const { standing } = shown.now;
        if (standing === "missing") {
            await vscode.env.openExternal(vscode.Uri.parse(RELEASES));
            return;
        }
        if (standing === "down") {
            shown.starting();
            connection.hurry();
        }
        // If it answers it is there, whatever macOS says. Somebody may run it from its source.
        if (!await openApp() && shown.now.standing === "starting") shown.missing();
    }

    function connect(): void {
        const address = vscode.workspace.getConfiguration("cortex").get("address", USUAL);
        if (!isHere(address)) log.error(`${address} is not on this Mac, so Cortex is looked for at ${USUAL}.`);
        connection.open(isHere(address) ? address : USUAL);
    }

    const listening = vscode.workspace.onDidChangeConfiguration((change) => { if (change.affectsConfiguration("cortex.address")) connect(); });
    connect();
    return {
        pressed(press) {
            if (press.type === "app") void app();
            else presses.tell(press);
        },
        say: (type, payload) => connection.say(type, payload),
        stands: ({ day }) => listen(day !== null && !isPaused(day)),
        close() {
            for (const part of [listening, lastUse, whereabouts, steps, participant]) part.dispose();
            front.listens(false);
            connection.close();
        },
    };
}
