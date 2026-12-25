/**
 * The relay as a Cloudflare Worker, with one Durable Object per link.
 *
 * It answers at the same three addresses as `cortex/link/server.py`, by the same
 * rules and within the same limits:
 *
 *     GET /v1/link/<space>                     a WebSocket for one linked Mac
 *     GET /v1/meet/<mailbox>?as=host|guest     a WebSocket for a first meeting
 *     GET /                                    one sentence that says what this is
 *
 * As there, a refusal and a goodbye mean what their number says, and 409 may mean
 * that the last connection of the same Mac is not known to be over yet.
 *
 * An object sleeps whenever nothing happens, and its connections stay open
 * meanwhile. What it needs to know about each of them is attached to the
 * connection, and everything else is in its storage. Between reading and writing
 * storage nothing is ever awaited, so no two events mix, and Cloudflare holds
 * back every letter until the records it speaks of are safe.
 */

import { DurableObject } from "cloudflare:workers";
import { randomUUID, timingSafeEqual } from "node:crypto";
import { sha256 } from "./envelope";
import {
    CHARS_A_MINUTE,
    HELLO_CHARS,
    HELLO_MS,
    LETTERS_A_MINUTE,
    LINES_A_LINK,
    MOST_PARTS,
    SHORTEST_KEY,
    UNREAD_CHARS,
} from "./limits";
import * as pure from "./meeting";
import { Records } from "./records";
import { HEAD_MS, type Known, type Outcome, Relay } from "./relay";
import { type Json, type Letter, MAX_FRAME_CHARS, Malformed, pack, unpack } from "./wire";

export interface Env {
    readonly LINK: DurableObjectNamespace<Link>;
    readonly MEETING: DurableObjectNamespace<Meeting>;
    /** Counts visits per address and minute. The limit is in `wrangler.jsonc`. */
    readonly VISITS: RateLimit;
    /** The secret that lets your Macs in. Until it is set, nobody gets in. */
    readonly DOOR_KEY?: string;
}

const TROUBLE = "something went wrong here";

const SENTENCE =
    "This is a relay for linked Macs that run Cortex: it passes on their letters, " +
    "which are sealed before they get here, and cannot read any of them.\n";

// -- at the door --------------------------------------------------------------

const WAYS = /^\/v1\/(?:link\/([0-9a-f]{32})|meet\/([0-9a-f]{32})\?as=(host|guest))$/;

export default {
    /**
     * Decide from the request alone, before any object is woken. A visit counts once
     * nothing else is in its way. Otherwise a page that is open on a linked Mac, or a
     * neighbour behind the same address, could use up all that the Macs there may make.
     */
    async fetch(request: Request, env: Env): Promise<Response> {
        const { pathname, search } = new URL(request.url);
        if (pathname + search === "/" && request.method === "GET") {
            return new Response(SENTENCE);
        }
        const [way, space, mailbox, role] = WAYS.exec(pathname + search) ?? [];
        if (way === undefined) {
            return refusal(404, "nothing here");
        }
        if (request.headers.has("Origin")) {
            // Browsers always say which page they act for. No page has any
            // business here, not even one that is open on a linked Mac.
            return refusal(403, "not for web pages");
        }
        const key = env.DOOR_KEY ?? "";
        if (key.length < SHORTEST_KEY) {
            return refusal(503, "no door key set");
        }
        if (role !== "guest" && !shows(request, key)) {
            return refusal(401, "door key needed", { "WWW-Authenticate": "Bearer" });
        }
        if (request.headers.get("Upgrade")?.toLowerCase() !== "websocket") {
            return refusal(426, "this is a WebSocket", { Upgrade: "websocket" });
        }
        // A guest has shown no key, and whether a host waits is not known yet. So
        // guests are counted apart.
        const who = role === "guest" ? `guest ${household(request)}` : household(request);
        const visit = await env.VISITS.limit({ key: who });
        if (!visit.success) {
            return refusal(429, "too many visits");
        }
        return space !== undefined
            ? env.LINK.getByName(space).fetch(request)
            : env.MEETING.getByName(mailbox as string).fetch(request);
    },
} satisfies ExportedHandler<Env>;

function refusal(status: number, why: string, headers: Record<string, string> = {}): Response {
    return new Response(`${why}\n`, { status, headers });
}

function shows(request: Request, key: string): boolean {
    const shown = request.headers.get("Authorization") ?? "";
    // Hashes have the same length, so not even that is given away.
    return timingSafeEqual(sha256(shown), sha256(`Bearer ${key}`));
}

/** Whom a visit is counted against: an address, or with IPv6 the 2^64 of one connection. */
function household(request: Request): string {
    const address = request.headers.get("CF-Connecting-IP") ?? "";
    const [head = "", tail = ""] = address.split("::");
    const [before, behind] = [head, tail].map((part) => part.split(":").filter(Boolean));
    if (!address.includes(":") || before === undefined || behind === undefined) {
        return address;
    }
    const zeros = new Array<string>(Math.max(0, 8 - before.length - behind.length)).fill("0");
    return [...before, ...zeros, ...behind].slice(0, 4).join(":");
}

// -- connections --------------------------------------------------------------

/** What one connection has said within the current minute. */
class Meter {
    private since = 0;
    private letters = 0;
    private chars = 0;

    allows(letter: string): boolean {
        const now = Date.now();
        if (now - this.since >= 60_000) {
            [this.since, this.letters, this.chars] = [now, 0, 0];
        }
        this.letters += 1;
        this.chars += letter.length;
        return this.letters <= LETTERS_A_MINUTE && this.chars <= CHARS_A_MINUTE;
    }
}

/** Take what somebody said for a letter, or refuse it. */
function read(text: string): Letter {
    let parts = 0;
    for (const _part of text.matchAll(/[[{,]/g)) {
        parts += 1;
        if (parts > MOST_PARTS) {
            throw new Malformed("too many parts");
        }
    }
    return unpack(text);
}

/** Connections that outlive the object they talk to, and what is attached to them. */
abstract class Switchboard<Attached> extends DurableObject<Env> {
    // Forgotten whenever the object sleeps, which it does only after nobody has
    // said anything for ten seconds.
    private readonly meters = new WeakMap<WebSocket, Meter>();

    /** A letter that arrived. */
    protected abstract heard(socket: WebSocket, letter: Letter, from: Attached): void;

    /** A connection that is over. */
    protected abstract left(socket: WebSocket, who: Attached): void;

    /** How long a letter from there may be. */
    protected longest(_from: Attached): number {
        return MAX_FRAME_CHARS;
    }

    /** Take a visitor in. */
    protected open(attached: Attached): { response: Response; socket: WebSocket } {
        const { 0: theirs, 1: socket } = new WebSocketPair();
        this.ctx.acceptWebSocket(socket);
        socket.serializeAttachment(attached);
        return { response: new Response(null, { status: 101, webSocket: theirs }), socket };
    }

    /** Every connection that is not over, and what is attached to it. */
    protected present(): [WebSocket, Attached][] {
        return this.ctx.getWebSockets().flatMap((socket): [WebSocket, Attached][] => {
            const attached = this.attachedTo(socket);
            return attached === null ? [] : [[socket, attached]];
        });
    }

    protected attachedTo(socket: WebSocket): Attached | null {
        return socket.deserializeAttachment() as Attached | null;
    }

    /** Pass a letter on. Whoever is gone already will ask for it when they return. */
    protected post(socket: WebSocket, text: string): void {
        if (socket.readyState === WebSocket.READY_STATE_OPEN) {
            socket.send(text);
        }
    }

    /** Hang up. Nothing that still arrives on this connection counts. */
    protected hangUp(socket: WebSocket, code = 1000, why = ""): void {
        socket.serializeAttachment(null);
        socket.close(code, why);
    }

    /** Hang up on somebody who is still here, and go on without them. */
    protected sendAway(socket: WebSocket, code: number, why: string): void {
        const who = this.attachedTo(socket);
        if (who !== null) {
            this.hangUp(socket, code, why);
            this.left(socket, who);
        }
    }

    override webSocketMessage(socket: WebSocket, said: string | ArrayBuffer): void {
        const from = this.attachedTo(socket);
        if (from === null) {
            return;
        }
        const text = typeof said === "string" ? said : "";
        const meter = this.meters.get(socket) ?? new Meter();
        this.meters.set(socket, meter);
        let [code, why] = [0, ""];
        if (!meter.allows(text)) {
            [code, why] = [1008, "too much at once"];
        } else if (text.length > this.longest(from)) {
            [code, why] = [1009, "too long"];
        } else {
            try {
                this.heard(socket, read(text), from);
                return;
            } catch (error) {
                [code, why] = error instanceof Malformed ? [1007, "not a letter"] : [1011, TROUBLE];
                if (!(error instanceof Malformed)) {
                    // What went wrong, but not with which data.
                    console.error(error instanceof Error ? error.name : TROUBLE);
                }
            }
        }
        this.sendAway(socket, code, why);
    }

    /** The other side has hung up, or is gone without a word. */
    override webSocketClose(socket: WebSocket): void {
        this.sendAway(socket, 1000, "");
    }

    override webSocketError(socket: WebSocket): void {
        this.webSocketClose(socket);
    }
}

// -- one link -----------------------------------------------------------------

type Caller = {
    readonly space: string;
    readonly line: string;
    /** What the relay needs to recognise this connection after it was rebuilt. */
    readonly known: Known | null;
};

export class Link extends Switchboard<Caller> {
    private readonly records = new Records(this.ctx.storage);
    private relay: Relay | null = null;
    /** Those who have yet to say who they are. The object stays awake for them. */
    private readonly waiting = new Map<WebSocket, ReturnType<typeof setTimeout>>();

    override fetch(request: Request): Response {
        if (this.present().length >= LINES_A_LINK) {
            return refusal(429, "too many connections");
        }
        const { host, pathname } = new URL(request.url);
        const caller = { space: pathname.slice(-32), line: randomUUID(), known: null };
        const { response, socket } = this.open(caller);
        const patience = setTimeout(() => this.sendAway(socket, 1008, "said nothing"), HELLO_MS);
        this.waiting.set(socket, patience);
        this.handle(socket, caller, (relay) => relay.connect(caller.line, host));
        return response;
    }

    protected heard(socket: WebSocket, letter: Letter, from: Caller): void {
        this.handle(socket, from, (relay) => relay.receive(from.line, letter, Date.now()));
    }

    protected override longest({ known }: Caller): number {
        return known?.[2] == null ? HELLO_CHARS : MAX_FRAME_CHARS;
    }

    protected left(socket: WebSocket, who: Caller): void {
        this.noLongerWaitingFor(socket);
        this.handle(socket, who, (relay) => relay.disconnect(who.line, Date.now()));
    }

    /**
     * Where somebody left off is news for one day, also if nobody comes to ask for it.
     * The Macs know that by themselves, so they are not told.
     */
    override alarm(): void {
        this.relay = null; // It is built again from the records.
        this.records.keep(new Map([["head", null]]));
    }

    /** Let the relay answer one thing: keep first, then send, then hang up. */
    private handle(socket: WebSocket, caller: Caller, event: (relay: Relay) => Outcome): void {
        const relay = this.relay ?? this.wake(caller);
        // Until all is done its memory may be ahead of its records. If anything
        // fails, the records are right and the memory goes.
        this.relay = null;
        const out = event(relay);
        // A link begins with its founder. What strangers say to one that does not
        // exist is not worth a row, or making up names would fill the storage.
        if (out.keep.size > 0 && (out.keep.has("roster/0001") || this.records.founded)) {
            this.records.keep(out.keep);
            if (out.keep.get("head") != null) {
                void this.ctx.storage.setAlarm(Date.now() + HEAD_MS);
            }
        }
        const sockets = new Map(this.present().map(([other, { line }]) => [line, other]));
        const written = new Map<Json, string>();
        for (const [line, letter] of out.send) {
            const text = written.get(letter) ?? pack(letter);
            written.set(letter, text);
            this.postTo(sockets.get(line), text);
        }
        for (const page of out.pages) {
            this.postTo(sockets.get(page.line), this.records.page(page));
        }
        for (const line of out.close) {
            const other = sockets.get(line);
            if (other !== undefined) {
                this.noLongerWaitingFor(other);
                this.hangUp(other);
            }
        }
        const known = relay.describe(caller.line);
        if (known !== null) {
            socket.serializeAttachment({ ...caller, known });
        }
        if (known?.[2] != null) {
            this.noLongerWaitingFor(socket);
        }
        this.relay = relay;
        for (const other of sockets.values()) {
            if (other.bufferedAmount > UNREAD_CHARS) {
                // It will not answer the goodbye either, so nobody waits for that.
                this.sendAway(other, 1013, "did not read");
            }
        }
    }

    /**
     * Build the relay from its records, and give it back its connections. The one
     * that woke it may be over already, and the relay has yet to hear of that.
     */
    private wake(caller: Caller): Relay {
        const relay = new Relay(caller.space, this.records.load());
        for (const { line, known } of [caller, ...this.present().map(([, other]) => other)]) {
            if (known !== null) {
                relay.resume(line, known);
            }
        }
        return relay;
    }

    private postTo(socket: WebSocket | undefined, text: string | null): void {
        if (socket !== undefined && text !== null) {
            this.post(socket, text);
        }
    }

    private noLongerWaitingFor(socket: WebSocket): void {
        clearTimeout(this.waiting.get(socket));
        this.waiting.delete(socket);
    }
}

// -- one meeting --------------------------------------------------------------

type Visitor = {
    readonly line: string;
    readonly role: pure.Role;
    readonly openedAt: number;
    readonly letters: number;
};

const HINDRANCES = { "nobody there": 404, taken: 409, over: 410 } as const;

/** Where two Macs first meet. All it knows is attached to their connections. */
export class Meeting extends Switchboard<Visitor> {
    override fetch(request: Request): Response {
        const role = new URL(request.url).searchParams.get("as") as pure.Role;
        const line = randomUUID();
        const now = Date.now();
        const meeting = meetingOf(this.present().map(([, visitor]) => visitor), now);
        const hindrance = meeting.join(line, role, now);
        if (hindrance !== null) {
            return refusal(HINDRANCES[hindrance], hindrance);
        }
        const { openedAt, letters } = meeting;
        void this.ctx.storage.setAlarm(openedAt + pure.MEETING_MS);
        return this.open({ line, role, openedAt, letters }).response;
    }

    protected heard(socket: WebSocket, letter: Letter, from: Visitor): void {
        // Whoever says goodbye right after a letter may not be present any more.
        const others = this.present().filter(([other]) => other !== socket);
        const visitors = [from, ...others.map(([, visitor]) => visitor)];
        const meeting = meetingOf(visitors, from.openedAt);
        if (meeting.passOn(from.line, letter).length === 0) {
            this.sendAway(socket, 1008, others.length > 0 ? "refused" : "nobody there");
            return;
        }
        const { letters } = meeting;
        socket.serializeAttachment({ ...from, letters });
        for (const [other, visitor] of others) {
            other.serializeAttachment({ ...visitor, letters });
            this.post(other, pack(letter));
        }
    }

    protected left(_socket: WebSocket, { role }: Visitor): void {
        if (role === "host") {
            this.endWith("nobody there");
        }
    }

    override alarm(): void {
        this.endWith("over");
    }

    private endWith(why: pure.Hindrance): void {
        for (const [socket] of this.present()) {
            this.hangUp(socket, 1000, why);
        }
    }
}

/** The meeting as those who take part in it remember it. */
function meetingOf(visitors: readonly Visitor[], now: number): pure.Meeting {
    const { openedAt, letters } = visitors[0] ?? { openedAt: now, letters: 0 };
    return new pure.Meeting(
        openedAt,
        new Map(visitors.map(({ line, role }) => [line, role])),
        letters,
    );
}
