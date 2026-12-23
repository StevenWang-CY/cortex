/**
 * A Cortex that is only pretended: it lets the browser in, sends documents,
 * hands out commands and believes receipts, all over real sockets.
 */
import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import { type WebSocket, WebSocketServer } from "ws";
import type { DayView, SuggestionView } from "../../between/snapshot";
import { toDo, toUndo } from "./commands";
import { dayNamed, momentOf, suggestionNamed } from "./documents";

export const KEY = "0123456789abcdef".repeat(4);
const HTTP = 19_472, SOCKET = 19_473;

interface Said { readonly type: string; readonly payload: Record<string, unknown>; readonly sequence: number; readonly correlation_id: string | null }

/** A day of the contract, moved to today: it is always half past three. */
export function today(name: string, rev: number): DayView {
    const day = dayNamed(name);
    const noon = (at: number) => new Date(at).setHours(12, 0, 0, 0);
    const now = Date.now();
    const by = noon(now) - noon(momentOf(day));
    const text = JSON.stringify(day).replace(/\b1[78]\d{11}\b/g, (at) => String(Number(at) + by));
    const date = new Date(now - 4 * 3_600_000);
    const iso = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
    return { ...JSON.parse(text) as DayView, day: iso, rev };
}

export class Cortex {
    readonly heard: Said[] = [];
    epoch = crypto.randomUUID();
    day = "two Macs";
    suggestion: SuggestionView | null = null;
    /** Where the first step of a suggestion leads. */
    target = "https://example.com/";
    /** The key the native host finds. */
    key = KEY;
    /** The key that opens the door, if that is another one. */
    takes: string | null = null;
    /** What is different about every day that is sent. */
    change: Partial<DayView> = {};
    /** How many lines have ended by themselves. */
    lost = 0;
    private rev = 0;
    private sequence = 0;
    private readonly lines = new Set<WebSocket>();
    private servers: { readonly http: Server; readonly socket: WebSocketServer } | null = null;
    private command: Awaited<ReturnType<typeof toDo>> | null = null;
    private instance = "";

    get running(): boolean { return this.servers !== null; }

    async start(): Promise<void> {
        if (this.servers) return;
        this.epoch = crypto.randomUUID();
        const http = createServer((request, response) => { this.answer(request, response); });
        const socket = new WebSocketServer({ host: "127.0.0.1", port: SOCKET });
        socket.on("connection", (line) => { this.greet(line); });
        this.servers = { http, socket };
        // Another test may still have the port. Then this one fails at once, and says why.
        await Promise.all([
            new Promise<void>((resolve, reject) => { http.once("error", reject).listen(HTTP, "127.0.0.1", resolve); }),
            new Promise((resolve, reject) => { socket.once("error", reject).once("listening", resolve); }),
        ]);
    }

    async stop(): Promise<void> {
        const { servers } = this;
        this.servers = null;
        // These do not end by themselves.
        this.lines.clear();
        if (!servers) return;
        for (const line of servers.socket.clients) line.terminate();
        servers.http.closeAllConnections();
        await Promise.all([
            new Promise((resolve) => servers.http.close(resolve)),
            new Promise((resolve) => servers.socket.close(resolve)),
        ]);
    }

    say(type: string, payload: object, more: object = {}): void {
        this.sequence += 1;
        const frame = JSON.stringify({ type, payload, sequence: this.sequence, boot_id: this.epoch, event_id: crypto.randomUUID(), ...more });
        for (const line of this.lines) line.send(frame);
    }

    sendDay(name = this.day, change: Partial<DayView> = {}): void {
        this.day = name;
        this.rev += 1;
        this.say("DAY_VIEW", { ...today(name, this.rev), ...this.change, ...change });
    }

    /** Put a suggestion of the contract on the screen, or take it away. */
    suggest(name: string | null, change: Partial<SuggestionView> = {}): void {
        this.rev += 1;
        const view = suggestionNamed(name ?? "proposed");
        const ends = view.ends === null || view.ends === undefined ? null : Date.now() + 240_000;
        this.suggestion = { ...view, ends, rev: this.rev, ...(name ? {} : { phase: "gone" }), ...change };
        this.say("SUGGESTION_VIEW", this.suggestion);
    }

    said(type: string): Said[] {
        return this.heard.filter((frame) => frame.type === type);
    }

    async until(type: string, count = 1, within = 20_000): Promise<Said> {
        const end = Date.now() + within;
        while (Date.now() < end) {
            const found = this.said(type)[count - 1];
            if (found) return found;
            await new Promise((resolve) => setTimeout(resolve, 20));
        }
        throw new Error(`no ${type} number ${count}; heard ${this.heard.map((frame) => frame.type).join(", ") || "nothing"}`);
    }

    // -- letting somebody in ------------------------------------------------------

    private greet(line: WebSocket): void {
        let known = false;
        line.on("close", () => { if (this.lines.delete(line)) this.lost += 1; });
        line.on("message", (data) => {
            const frame = JSON.parse(String(data)) as Said;
            this.heard.push(frame);
            if (frame.type === "AUTH") {
                if (frame.payload.auth_token !== (this.takes ?? this.key)) { line.close(1011, "invalid auth token"); return; }
                known = true;
                line.send(JSON.stringify({ type: "AUTH_OK", payload: { selected_protocol_version: "2.0" }, sequence: 0, boot_id: this.epoch }));
            } else if (!known) {
                line.close(1011, "auth required");
            } else if (frame.type === "IDENTIFY") {
                this.lines.add(line);
                this.instance = String(frame.payload.client_instance_id);
                this.say("SETTINGS_SYNC", { execution_mode: "authorized", minimum_consent_revision: 0 });
                this.sendDay();
                if (this.suggestion) this.say("SUGGESTION_VIEW", { ...this.suggestion, rev: ++this.rev });
            } else {
                void this.take(frame);
            }
        });
    }

    // -- doing as it is told ----------------------------------------------------------

    private async take({ type, payload }: Said): Promise<void> {
        if (type === "PAUSE_ACT") this.sendDay(payload.kind === "resume" ? "two Macs" : payload.kind === "day" ? "day ended" : "paused");
        if (type === "GOAL_SET") this.sendDay(payload.title ? "two Macs" : "no goal", payload.title ? { title: String(payload.title) } : {});
        if (type === "SUGGESTION_ACT") await this.act(payload);
        if (type === "INTERVENTION_RECEIPT") this.settle(payload);
        if (type === "SHUTDOWN") void this.stop();
    }

    private async act({ act, id, manifest_sha256: digest, step_ids: steps }: Record<string, unknown>): Promise<void> {
        const shown = this.suggestion;
        if (!shown || shown.id !== id) return;
        if (act === "not_now" || act === "close") this.suggest(null);
        if (act === "do" && digest === shown.manifest_sha256 && JSON.stringify(steps) === JSON.stringify(shown.step_ids)) {
            this.suggest("working");
            this.command = await toDo({ id: shown.id, target: this.target, epoch: this.epoch });
            this.say("INTERVENTION_APPLY", this.command);
        }
        if (act === "undo" && this.command) {
            this.suggest("taking back");
            this.say("INTERVENTION_RESTORE", toUndo(this.command, this.instance));
        }
    }

    private settle(payload: Record<string, unknown>): void {
        const [receipt] = payload.receipts as { receipt_id: string; phase: string; status: string }[];
        if (!receipt) return;
        const doing = receipt.phase === "apply", good = receipt.status !== "failed";
        this.say("INTERVENTION_TRANSACTION_STATE", {
            intervention_id: payload.intervention_id, authorization_id: payload.authorization_id, manifest_sha256: payload.manifest_sha256,
            state: doing ? (good ? "applied" : "failed") : good ? "restored" : "restore_failed",
            receipt_results: [{ receipt_id: receipt.receipt_id }],
        });
        this.suggest(doing ? (good ? "done" : "nothing changed") : good ? "undone" : "uncertain");
    }

    // -- the other door ------------------------------------------------------------------

    private answer(request: IncomingMessage, response: ServerResponse): void {
        response.setHeader("Access-Control-Allow-Origin", request.headers.origin ?? "*");
        response.setHeader("Access-Control-Allow-Headers", "X-Cortex-Auth-Token");
        if (request.method === "OPTIONS") { response.end(); return; }
        if (request.url === "/shutdown" && request.headers["x-cortex-auth-token"] !== this.key) response.statusCode = 401;
        response.end("{}");
        if (request.url === "/shutdown" && response.statusCode === 200) void this.stop();
    }
}
