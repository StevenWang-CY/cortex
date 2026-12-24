/**
 * One window of an editor with the whole extension in it, as a program of its own. It is really
 * connected to a Cortex. What somebody does in the window stands on its input, a line of JSON at a
 * time, and what the page of the panel gets goes out in the same way.
 */
import path from "node:path";
import { createInterface } from "node:readline";
import { playTime } from "../../../browser_extension/tests/together/time";
import { activate } from "../../src/extension";
import { VIEW } from "../../src/panel/panel";
import { contextOf } from "../editor/extension";
import { installGit, repository } from "../editor/git";
import { DiagnosticSeverity, Range } from "../editor/shapes";
import { env, newWorld } from "../editor/vscode";
import { SideBarView } from "../editor/webview";
import type { Order, Said, Seen } from "./orders";

const [, , folder = "", work = "", port = "", ahead = "0"] = process.argv;
playTime(Number(ahead));

const say = (said: Said): void => { process.stdout.write(`${JSON.stringify(said)}\n`); };
const world = newWorld(), panel = new SideBarView();
env.appName = "Visual Studio Code";
world.folders = [work];
world.settings.set("cortex.address", `ws://127.0.0.1:${port}`);
installGit(world, [repository(work, { branch: "main", remotes: { origin: "git@github.com:mira/shop.git" } })]);
panel.passes = (picture) => { say({ picture }); };

function follow(order: Order): unknown {
    switch (order.does) {
        case "time": return playTime(order.ahead);
        case "panel": return panel.says(order.message);
        case "opens": return world.window.opens(path.join(work, order.file), order.line);
        case "finds":
            world.diagnostics.push({
                message: order.message, source: "Pyright", code: order.code, severity: DiagnosticSeverity.Error,
                range: new Range(order.line - 1, 0, order.line - 1, 10),
            });
            return undefined;
        case "solves":
            world.diagnostics = [];
            return undefined;
        case "saves": return world.window.saves();
        case "ran": return world.commandEnded.fire({ exitCode: order.code });
        case "focus": return world.focus(order.on);
        case "look": return look();
    }
}

function look(): Seen {
    return {
        files: world.window.looks, boxes: world.boxes, log: world.log,
        bar: world.statusBar.filter((one) => one.visible && !one.gone).map(({ text, tooltip }) => ({ text, tooltip })),
    };
}

await activate(contextOf(folder));
world.views.get(VIEW)?.resolveWebviewView(panel.view);
say({ up: panel.documents.at(-1) ?? "" });
createInterface({ input: process.stdin }).on("line", (line) => {
    const { id, ...order } = JSON.parse(line) as Order & { readonly id: number };
    try {
        say({ id, done: follow(order) ?? null });
    } catch (error) {
        say({ id, failed: String(error) });
    }
}).on("close", () => process.exit(0));
