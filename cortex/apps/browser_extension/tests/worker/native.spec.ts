import { beforeEach, describe, expect, it, vi } from "vitest";
import { Key } from "../../worker/connection/key";
import { ask, type Command, Unanswered } from "../../worker/native";
import { Chrome } from "../support/chrome";

const KEY = "0123456789abcdef".repeat(4);

let chrome: Chrome;
const asked: unknown[] = [];
beforeEach(() => {
    chrome = Chrome.install();
    asked.length = 0;
});

function answers(answer: unknown): void {
    chrome.host = (message) => { asked.push(message); return answer; };
}

const why = async (command: Command, within?: number) => ask(command, within).then(
    () => "answered", (error: unknown) => (error instanceof Unanswered ? error.why : String(error)),
);

describe("asking the native host", () => {
    it.each([
        ["get_auth_token", { command: "get_auth_token", status: "ok", auth_token: KEY }, KEY],
        ["launch", { command: "launch", status: "launched", error: null }, "launched"],
        ["launch", { command: "launch", status: "already_running", error: null }, "already_running"],
        ["launch", { command: "launch", status: "timeout", error: "still starting" }, "timeout"],
        ["stop", { command: "stop", status: "stopped", error: null }, "stopped"],
        ["raise_dashboard", { command: "raise_dashboard", status: "ok", http_status: 200 }, "ok"],
    ] as const)("%s", async (command, answer, meaning) => {
        answers(answer);
        await expect(ask(command)).resolves.toBe(meaning);
        expect(asked).toEqual([command === "raise_dashboard" ? { command, target: "dashboard" } : { command }]);
    });

    it.each([
        ["an error", "stop", { command: "stop", status: "error", error: "it is still there" }],
        ["an error without a command", "launch", { command: "error", status: "error", error: "unknown_command" }],
        ["the answer to another question", "stop", { command: "status", status: "stopped" }],
        ["a key that is none", "get_auth_token", { command: "get_auth_token", status: "ok", auth_token: "short" }],
        ["a word nobody knows", "launch", { command: "launch", status: "probably" }],
        ["nothing", "launch", undefined],
    ] as const)("does not take %s for a good answer", async (_, command, answer) => {
        answers(answer);
        await expect(why(command)).resolves.toBe("failed");
    });

    it("knows the difference between a host that is missing and one that failed", async () => {
        await expect(why("launch")).resolves.toBe("missing");
        chrome.host = () => { throw new Error("Access to the specified native messaging host is forbidden."); };
        await expect(why("launch")).resolves.toBe("missing");
        chrome.host = () => { throw new Error("Native host has exited."); };
        await expect(why("launch")).resolves.toBe("failed");
    });

    it("does not wait for ever", async () => {
        chrome.host = () => new Promise(() => undefined);
        await expect(why("launch", 5)).resolves.toBe("late");
    });
});

describe("the key", () => {
    it("is asked for once, until the browser closes", async () => {
        answers({ command: "get_auth_token", status: "ok", auth_token: KEY });
        const key = new Key(ask);
        await expect(Promise.all([key.get(), key.get()])).resolves.toEqual([KEY, KEY]);
        await expect(new Key(ask).get()).resolves.toBe(KEY);
        expect(asked).toHaveLength(1);
        chrome.session.clear();
        await new Key(ask).get();
        expect(asked).toHaveLength(2);
    });

    it("is asked for anew when Cortex did not take it", async () => {
        answers({ command: "get_auth_token", status: "ok", auth_token: KEY });
        const key = new Key(ask);
        await key.get();
        await key.forget();
        await key.get();
        expect(asked).toHaveLength(2);
    });

    it("is never written to the disk", async () => {
        answers({ command: "get_auth_token", status: "ok", auth_token: KEY });
        await new Key(ask).get();
        expect(JSON.stringify(await chrome.local.get())).not.toContain(KEY);
    });

    /** What is said about it, one after another. */
    async function known(milliseconds = 0): Promise<boolean[]> {
        const said: boolean[] = [];
        new Key(ask).known((there) => { said.push(there); });
        await vi.advanceTimersByTimeAsync(milliseconds);
        return said;
    }

    it("tells whether the app has introduced itself to this browser", async () => {
        vi.useFakeTimers();
        await expect(known()).resolves.toEqual([false]);
        chrome.host = () => { throw new Error("Native host has exited."); };
        await expect(known()).resolves.toEqual([true]);
        answers({ command: "get_auth_token", status: "ok", auth_token: KEY });
        await expect(known()).resolves.toEqual([true]);
        expect(vi.getTimerCount()).toBe(0);
        vi.useRealTimers();
    });

    it("does not keep the pages waiting, and corrects itself", async () => {
        vi.useFakeTimers();
        chrome.host = () => new Promise((_, reject) => { setTimeout(() => { reject(new Error("Specified native messaging host not found.")); }, 3_000); });
        await expect(known(999)).resolves.toEqual([]);
        await expect(known(2_000)).resolves.toEqual([true]);
        await expect(known(3_000)).resolves.toEqual([true, false]);
        vi.useRealTimers();
    });

    it("can be asked for again after it could not be given", async () => {
        const key = new Key(ask);
        await expect(key.get()).rejects.toThrow();
        answers({ command: "get_auth_token", status: "ok", auth_token: KEY });
        await expect(key.get()).resolves.toBe(KEY);
    });
});

it("asks at the address the app installs it by", async () => {
    const names: string[] = [];
    chrome.host = (_, name) => { names.push(name); return { command: "stop", status: "stopped" }; };
    await ask("stop");
    expect(names).toEqual(["com.cortex.launcher.test"]);
});
