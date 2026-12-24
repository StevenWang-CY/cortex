/** Whoever listens where Cortex does. Real sockets, on a port of its own. */
import { randomUUID } from "node:crypto";
import { type WebSocket, WebSocketServer } from "ws";

export interface Said {
    readonly type: string;
    readonly payload: Record<string, unknown>;
    readonly [field: string]: unknown;
}

export class Door {
    readonly said: Said[] = [];
    readonly guests: WebSocket[] = [];
    epoch = "epoch-1";
    /** What it does with a guest that shows its key. */
    welcome: (guest: WebSocket) => void = (guest) => this.send(guest, "AUTH_OK", { selected_protocol_version: "2.0" });

    private constructor(private readonly server: WebSocketServer) {
        server.on("connection", (guest) => {
            this.guests.push(guest);
            guest.on("message", (data) => {
                const said = JSON.parse((data as Buffer).toString()) as Said;
                this.said.push(said);
                if (said.type === "AUTH") this.welcome(guest);
            });
        });
    }

    static open(port = 0, options: { autoPong?: boolean } = {}): Promise<Door> {
        const server = new WebSocketServer({ host: "127.0.0.1", port, ...options });
        return new Promise((resolve, reject) => {
            server.on("error", reject);
            server.on("listening", () => resolve(new Door(server)));
        });
    }

    get port(): number {
        return (this.server.address() as { port: number }).port;
    }

    get address(): string {
        return `ws://127.0.0.1:${this.port}`;
    }

    /** What was said, in its order. That the panel can be seen goes along with every greeting, and is left out. */
    get types(): string[] {
        return this.said.map(({ type }) => type).filter((type) => type !== "PAGE_WATCH");
    }

    send(guest: WebSocket | undefined, type: string, payload: object, more: object = {}): void {
        guest?.send(JSON.stringify({ type, payload, event_id: randomUUID(), boot_id: this.epoch, ...more }));
    }

    close(): Promise<void> {
        for (const guest of this.guests) guest.terminate();
        return new Promise((resolve) => { this.server.close(() => resolve()); });
    }
}
