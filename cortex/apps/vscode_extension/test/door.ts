/** Whoever listens where Cortex does. Real sockets, on a port of its own. */
import { randomUUID } from "node:crypto";
import { type WebSocket, WebSocketServer } from "ws";
import { answerTo, type Made } from "../../../../packages/countermand/ts/test/other-side";

export interface Said {
    readonly type: string;
    readonly payload: Record<string, unknown>;
    readonly [field: string]: unknown;
}

export const KEY = "k".repeat(43);

export class Door {
    readonly said: Said[] = [];
    readonly guests: WebSocket[] = [];
    epoch = "epoch-1";
    /** What is different about its proof, if it is none of Cortex. */
    made: Made = {};
    /** What it does with a guest that wants to come in. Cortex proves that it knows the key. */
    meet: (guest: WebSocket, asks: Said["payload"]) => unknown = (guest, asks) => this.proves(guest, asks);
    /** What it does with a guest that has proven the same. */
    welcome: (guest: WebSocket) => void = (guest) => this.send(guest, "AUTH_OK", {});
    /** The proof that each guest has to give. */
    private readonly wants = new Map<WebSocket, string>();

    private constructor(private readonly server: WebSocketServer) {
        server.on("connection", (guest) => {
            this.guests.push(guest);
            guest.on("message", (data) => {
                const said = JSON.parse((data as Buffer).toString()) as Said;
                this.said.push(said);
                if (said.type === "AUTH") this.meet(guest, said.payload);
                if (said.type !== "AUTH_PROOF") return;
                if (said.payload.proof === this.wants.get(guest)) this.welcome(guest);
                else guest.close(1011, "invalid proof");
            });
        });
    }

    static open(port = 0, options: { autoPong?: boolean; host?: string } = {}): Promise<Door> {
        const server = new WebSocketServer({ host: "127.0.0.1", port, ...options });
        return new Promise((resolve, reject) => {
            server.on("error", reject);
            server.on("listening", () => resolve(new Door(server)));
        });
    }

    get port(): number {
        return (this.server.address() as { port: number }).port;
    }

    /** Where it listens, as it calls that in its proof. */
    get place(): string {
        const { address, port } = this.server.address() as { address: string; port: number };
        return `${address.includes(":") ? `[${address}]` : address}:${port}`;
    }

    get address(): string {
        return `ws://${this.place}`;
    }

    /** What was said, in its order. That the panel can be seen goes along with every greeting, and is left out. */
    get types(): string[] {
        return this.said.map(({ type }) => type).filter((type) => type !== "PAGE_WATCH");
    }

    async proves(guest: WebSocket, asks: Said["payload"]): Promise<void> {
        const { says, wants } = await answerTo(asks, { key: KEY, at: this.place, ...this.made });
        this.wants.set(guest, wants);
        this.send(guest, "AUTH_PROOF", says);
    }

    send(guest: WebSocket | undefined, type: string, payload: object, more: object = {}): void {
        guest?.send(JSON.stringify({ type, payload, event_id: randomUUID(), boot_id: this.epoch, ...more }));
    }

    close(): Promise<void> {
        for (const guest of this.guests) guest.terminate();
        return new Promise((resolve) => { this.server.close(() => resolve()); });
    }
}
