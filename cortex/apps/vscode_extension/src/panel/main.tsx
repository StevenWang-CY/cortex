/** The page of the panel: it draws what the extension sends, and tells what was pressed. */
import { render } from "preact";
import { pressOnce } from "@shared/ui/once";
import { listenHere } from "@shared/ui/said";
import type { Picture, Press } from "./between";
import { Page } from "./page";
import "./panel.css";

declare function acquireVsCodeApi(): { postMessage(press: Press): void };

const editor = acquireVsCodeApi();
const page = document.getElementById("app");
let picture: Picture | null = null;

function draw(): void {
    if (!picture || !page) return;
    const width = document.documentElement.clientWidth;
    render(<Page snapshot={picture.snapshot} width={width} onPress={(press) => editor.postMessage(press)} />, page);
}

function isPicture(message: unknown): message is Picture {
    return typeof message === "object" && message !== null && "type" in message && message.type === "picture";
}

window.addEventListener("message", ({ data }: MessageEvent<unknown>) => {
    if (!isPicture(data)) return;
    picture = data;
    draw();
});
new ResizeObserver(draw).observe(document.documentElement);
pressOnce(document);
listenHere(document);
editor.postMessage({ type: "ready" });
