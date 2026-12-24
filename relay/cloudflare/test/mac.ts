/** Macs for tests: they can sign, and they remember what the relay told them. */

import { env } from "cloudflare:workers";
import { generateKeyPairSync, randomBytes, randomInt, sign } from "node:crypto";
import { vi } from "vitest";
import { NO_ENTRY } from "../src/chain";
import { canonical, encode, sha256 } from "../src/envelope";
import worker, { type Env } from "../src/index";
import { HANDED_BYTES } from "../src/roster";
import { type Json, type Letter, pack, unpack } from "../src/wire";

export const newId = (): string => randomBytes(16).toString("hex");
export const fingerprint = (statement: Json): string => sha256(canonical(statement)).toString("hex");
export const linkTo = (space: string): string => `/v1/link/${space}`;

type Asking = {
    readonly headers?: Record<string, string>;
    readonly bindings?: { readonly [Name in keyof Env]?: Env[Name] | undefined };
    readonly method?: string;
};

/** Ask the Worker for something, as somebody who wants a WebSocket and has the door key. */
export function ask(path: string, { headers = {}, bindings, method }: Asking = {}): Promise<Response> {
    const request = new Request(`https://relay.example${path}`, {
        method: method ?? "GET",
        headers: {
            Upgrade: "websocket",
            Authorization: `Bearer ${env.DOOR_KEY}`,
            // Somebody else every time, or the tests would use up each other's visits.
            "CF-Connecting-IP": `10.${randomInt(256)}.${randomInt(256)}.${randomInt(256)}`,
            ...headers,
        },
    });
    return worker.fetch(request, { ...env, ...bindings } as Env);
}

/** Our end of a connection to the relay. */
export class Line {
    readonly heard: Letter[] = [];
    /** What the relay said when this Mac was let in. */
    welcome: Letter = {};
    closed: readonly [code: number, why: string] | null = null;

    private constructor(readonly socket: WebSocket) {
        socket.addEventListener("message", ({ data }) => {
            this.heard.push(unpack(String(data)));
        });
        socket.addEventListener("close", ({ code, reason }) => {
            this.closed = [code, reason];
        });
        socket.accept();
    }

    static async open(path: string, asking?: Asking): Promise<Line> {
        const response = await ask(path, asking);
        if (response.webSocket === null) {
            throw new Error(`${response.status} ${await response.text()}`);
        }
        return new Line(response.webSocket);
    }

    say(letter: Json): void {
        this.socket.send(pack(letter));
    }

    /** Wait for a letter of this kind, and take it and all before it. */
    async hear(op: string): Promise<Letter> {
        const found = (): number => this.heard.findIndex((letter) => letter["op"] === op);
        await vi.waitUntil(() => found() >= 0, { timeout: 5_000 });
        return this.heard.splice(0, found() + 1).at(-1) as Letter;
    }

    async goodbye(): Promise<readonly [code: number, why: string]> {
        return vi.waitUntil(() => this.closed, { timeout: 15_000 });
    }
}

export class Mac {
    readonly id = newId();
    private readonly keys = generateKeyPairSync("ed25519");

    private sign(purpose: string, content: Uint8Array): string {
        const signed = Buffer.concat([
            Buffer.from(`cortex-link/v1/sign/${purpose}\0`),
            sha256(content),
        ]);
        return encode(sign(null, signed, this.keys.privateKey));
    }

    get card(): Letter {
        const { x } = this.keys.publicKey.export({ format: "jwk" });
        return { mac: this.id, signing: String(x), agreeing: encode(Buffer.alloc(32, 7)) };
    }

    /** The `n`th statement about who belongs. */
    statement(n: number, prev: string, content: Letter): Letter {
        const body = { n, prev, by: this.id, ...content };
        return { ...body, sig: this.sign("roster", canonical(body)) };
    }

    get founding(): Letter {
        return this.statement(1, NO_ENTRY, { adds: this.card });
    }

    private entry(space: string, seq: number, prev: string, sealed: Buffer): Letter {
        const header = { v: 1, space, mac: this.id, seq, prev, at: [1, 0, this.id], epoch: 1 };
        const signed = Buffer.concat([canonical(header), Buffer.from("\n"), sealed]);
        return { ...header, box: encode(sealed), sig: this.sign("entry", signed) };
    }

    /** Connect, and answer the challenge. A founder says so every time. */
    async connect(space: string, founder = false): Promise<Line> {
        const line = await Line.open(linkTo(space));
        const { nonce, audience } = (await line.hear("prove")) as { nonce: Json; audience: Json };
        const proof = this.sign("hello", canonical({ space, nonce, audience }));
        const who = founder
            ? { op: "found", statement: this.founding }
            : { op: "hello", mac: this.id };
        line.say({ ...who, proof, token: 0 });
        line.welcome = await line.hear("welcome");
        return line;
    }

    /** As the founder of a link, let a second Mac in. */
    async letIn(line: Line, who: Mac): Promise<void> {
        const statement = this.statement(2, fingerprint(this.founding), { adds: who.card });
        line.say({ op: "roster", statement });
        await line.hear("roster");
    }

    /** As the founder, shut the second Mac out again. It has not written anything. */
    async shutOut(line: Line, who: Mac): Promise<void> {
        const before = this.statement(2, fingerprint(this.founding), { adds: who.card });
        const keys = { [this.id]: encode(Buffer.alloc(HANDED_BYTES)) };
        const content = { removes: who.id, last: [0, NO_ENTRY], keys };
        line.say({ op: "roster", statement: this.statement(3, fingerprint(before), content) });
        await line.hear("roster");
    }

    /** The first entry of this Mac's log. */
    append(line: Line, space: string, sealed = Buffer.from("sealed")): void {
        line.say({ op: "append", entry: this.entry(space, 1, NO_ENTRY, sealed) });
    }
}
