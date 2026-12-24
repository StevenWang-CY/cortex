import * as vscode from "vscode";
import { isPaused } from "@shared/wire/front";
import { APART } from "./apart";
import type { Snapshot } from "./snapshot";

/** One word in the corner while Cortex is there. Otherwise that it isn’t, or until when it is paused. A press opens the panel. */
export class StatusBar implements vscode.Disposable {
    private readonly item = vscode.window.createStatusBarItem("cortex", vscode.StatusBarAlignment.Right, 100);

    constructor(opens: string) {
        this.item.name = "Cortex";
        this.item.text = "Cortex";
        this.item.command = opens;
        this.item.show();
    }

    show(snapshot: Snapshot): void {
        this.item.text = textOf(snapshot);
        this.item.tooltip = moreOf(snapshot);
    }

    dispose(): void {
        this.item.dispose();
    }
}

function textOf({ standing, day }: Snapshot): string {
    if (!day && standing !== "looking") return APART[standing].short;
    return day?.quieted && isPaused(day) ? day.quieted.title : "Cortex";
}

function moreOf({ standing, day }: Snapshot): string {
    if (!day) return standing === "looking" ? "Cortex" : APART[standing].title;
    const quiet = day.quieted?.kind === "quiet" ? `${day.quieted.title}.` : "";
    return [day.title, day.detail, quiet].filter(Boolean).join("\n");
}
