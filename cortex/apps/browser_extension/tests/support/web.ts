/** The web, played by this machine: every address leads here, whatever its host, and nothing leaves the Mac. */
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createServer, type Server } from "node:https";
import { tmpdir } from "node:os";
import path from "node:path";

interface Answer {
    readonly title?: string;
    readonly body?: string;
    /** The site sends whoever comes here to another page. */
    readonly sendsTo?: string;
    /** How long the site takes to answer. */
    readonly after?: number;
}

const LECTURE = "https://www.youtube.com/watch?v=1";
/** What stands on a page about which nothing else is said. */
const LINKS = `<p>A page</p><a id="on" href="${LECTURE}">on</a> <a id="new" target="_blank" href="${LECTURE}">new</a>`;

export class Web {
    /** What was asked for, in this order. */
    readonly asked: string[] = [];
    private readonly pages = new Map<string, Answer>();
    private constructor(private readonly server: Server) {}

    static async open(): Promise<Web> {
        const web: Web = new Web(createServer(certificate(), (request, response) => {
            const address = `https://${(request.headers.host ?? "").replace(/:\d+$/, "")}${request.url ?? "/"}`;
            web.asked.push(address);
            const { title = address, body = LINKS, sendsTo, after = 0 } = web.pages.get(address) ?? {};
            setTimeout(() => {
                response.writeHead(sendsTo ? 302 : 200, sendsTo ? { location: sendsTo } : { "content-type": "text/html" });
                response.end(`${title && `<title>${title}</title>`}${body}`);
            }, after);
        }));
        await new Promise<void>((resolve) => { web.server.listen(0, "127.0.0.1", resolve); });
        return web;
    }

    /** What the browser has to be told, so that it comes here. */
    get flags(): readonly string[] {
        const { port } = this.server.address() as { port: number };
        return ["--ignore-certificate-errors", `--host-resolver-rules=MAP * 127.0.0.1:${port}, EXCLUDE 127.0.0.1`];
    }

    has(address: string, answer: Answer): void { this.pages.set(address, answer); }

    async close(): Promise<void> {
        this.server.closeAllConnections();
        await new Promise((resolve) => this.server.close(resolve));
    }
}

/** Good for one day, and for nobody but a browser that was told to believe anything. */
function certificate(): { readonly key: Buffer; readonly cert: Buffer } {
    const folder = mkdtempSync(path.join(tmpdir(), "cortex-web-"));
    const [key, cert] = [path.join(folder, "key.pem"), path.join(folder, "cert.pem")];
    try {
        execFileSync("openssl", ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert, "-days", "1", "-subj", "/CN=test"], { stdio: "ignore" });
        return { key: readFileSync(key), cert: readFileSync(cert) };
    } finally {
        rmSync(folder, { recursive: true, force: true });
    }
}
