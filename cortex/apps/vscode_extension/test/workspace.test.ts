/** What Cortex can learn about this window, and what never leaves it. */
import { mkdirSync, mkdtempSync, realpathSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { nameOf, namesOf } from "../src/workspace/repositories";
import { workspaceReport } from "../src/workspace/report";
import { installGit, repository } from "./editor/git";
import { Uri } from "./editor/shapes";
import { newWorld, type World } from "./editor/vscode";

const NAME = "github.com/somebody/parser";
const EMPTY = { pages: [], file: null, repositories: [] };

describe("the name of a repository", () => {
    it.each([
        "https://github.com/somebody/parser", "https://github.com/somebody/parser.git", "https://github.com/somebody/parser/",
        "http://GitHub.com/Somebody/Parser.git", "https://token@github.com/somebody/parser.git", "https://somebody:secret@github.com/somebody/parser.git",
        "git@github.com:somebody/parser.git", "github.com:somebody/parser", "ssh://git@github.com/somebody/parser.git",
        "ssh://git@github.com:22/somebody/parser.git", "ssh://git@ssh.github.com:443/somebody/parser.git", "git://github.com/somebody/parser.git",
        "git+ssh://git@github.com/somebody/parser.git", "  https://github.com/somebody/parser.git\n",
        "https://www.github.com/somebody/parser", "git@github.com:/somebody/parser.git",
    ])("is the same, whoever signs in and through whichever door: %s", (address) => expect(nameOf(address)).toBe(NAME));

    it.each([
        ["https://gitlab.com/group/team/tool.git", "gitlab.com/group/team/tool"],
        ["git@altssh.gitlab.com:group/tool.git", "gitlab.com/group/tool"],
        ["ssh://git@altssh.bitbucket.org:443/team/tool.git", "bitbucket.org/team/tool"],
        ["ssh://git@git.example.org:2222/~somebody/tool.git", "git.example.org/~somebody/tool"],
        [`https://github.com/somebody/${"p".repeat(180)}`, `github.com/somebody/${"p".repeat(180)}`],
    ])("%s is %s", (address, name) => expect(nameOf(address)).toBe(name));

    // Each server has one address for https and another one for ssh.
    it.each([
        ["azure", "https://org@dev.azure.com/org/project/_git/tool", "git@ssh.dev.azure.com:v3/org/project/tool", "dev.azure.com/org/project/tool"],
        ["azure, in a project of the same name", "https://dev.azure.com/org/_git/tool", "git@ssh.dev.azure.com:v3/org/tool/tool", "dev.azure.com/org/tool/tool"],
        ["Bitbucket on a server of one's own", "https://git.example.org/scm/team/tool.git", "ssh://git@git.example.org:7999/team/tool.git", "git.example.org/team/tool"],
        ["Bitbucket, of a person", "https://git.example.org/scm/~me/tool.git", "ssh://git@git.example.org:7999/~me/tool.git", "git.example.org/~me/tool"],
    ])("is the same through both doors of %s", (_what, https, ssh, name) => expect([nameOf(https), nameOf(ssh)]).toEqual([name, name]));

    it.each([
        "/Users/somebody/work/parser", "../parser", "~/parser", "file:///Users/somebody/parser", "C:\\work\\parser", "",
        "https://github.com", "https://github.com/", "http://localhost:3000/somebody/parser", "http://127.0.0.1/somebody/parser", "ssh://[::1]/parser",
        "https://", "https://exa mple/parser", "ext::sh -c whoami", `https://github.com/somebody/${"p".repeat(300)}`,
    ])("is not made from a place on this Mac, or from nonsense: %j", (address) => expect(nameOf(address)).toBeNull());

    it("is that of the one it was cloned from, then the others, each once", () => {
        const remotes = { mirror: "/backup/parser", fork: "git@github.com:me/parser.git", origin: `https://${NAME}`, also: `git@github.com:somebody/parser.git` };
        expect(namesOf(repository("/work", { remotes }))).toEqual([NAME, "github.com/me/parser"]);
    });

    it("is also that of the place it is pushed to", () => {
        const { state } = repository("/work", { remotes: { origin: `https://${NAME}` } });
        const pushed = state.remotes.map((remote) => ({ ...remote, pushUrl: "git@github.com:me/parser.git" }));
        expect(namesOf({ ...repository("/work"), state: { ...state, remotes: pushed } })).toEqual([NAME, "github.com/me/parser"]);
    });
});

describe("the report about what is open", () => {
    let outside: string;
    let root: string;
    let world: World;
    const remotes = { origin: `https://somebody:secret@${NAME}.git` };

    beforeEach(() => {
        outside = realpathSync(mkdtempSync(path.join(tmpdir(), "cortex-report-")));
        root = path.join(outside, "work");
        mkdirSync(path.join(root, "src"), { recursive: true });
        mkdirSync(path.join(root, ".git"));
        for (const name of ["src/parser.ts", ".git/COMMIT_EDITMSG", ".env"]) writeFileSync(path.join(root, name), "a line of code\n".repeat(300));
        writeFileSync(path.join(outside, "elsewhere.ts"), "a line of code\n");
        world = newWorld();
    });
    afterEach(() => {
        vi.useRealTimers();
        rmSync(outside, { recursive: true, force: true });
    });

    it("names the repositories, the file in one of them, the line and the branch, and nothing else", async () => {
        installGit(world, [repository(root, { remotes, branch: "fix/parser" })]);
        world.window.opens(path.join(root, "src/parser.ts"), 212);
        const report = await workspaceReport();
        expect(report).toEqual({
            pages: [], file: { repository: NAME, path: "src/parser.ts", line: 212, branch: "fix/parser" }, repositories: [NAME],
        });
        for (const secret of [outside, "secret", "a line of code"]) expect(JSON.stringify(report)).not.toContain(secret);
    });

    it("is about the file in front, also after a click into the output below", async () => {
        installGit(world, [repository(root, { remotes })]);
        world.window.opens(path.join(root, "src/parser.ts"), 212);
        world.window.elsewhere = { uri: Uri.parse("output:tasks"), text: "" };
        expect((await workspaceReport()).file).toMatchObject({ path: "src/parser.ts", line: 212 });
    });

    it("is about where they are, if they have the file open twice", async () => {
        installGit(world, [repository(root, { remotes })]);
        world.window.opens(path.join(root, "src/parser.ts"), 7);
        world.window.opens(path.join(root, "src/parser.ts"), 212, { beside: true });
        expect((await workspaceReport()).file).toMatchObject({ line: 212 });
    });

    it("has as much of a long branch name as Cortex takes", async () => {
        installGit(world, [repository(root, { remotes, branch: `feature/${"b".repeat(300)}` })]);
        world.window.opens(path.join(root, "src/parser.ts"));
        expect((await workspaceReport()).file?.branch).toBe(`feature/${"b".repeat(192)}`);
    });

    it.each([
        ["nothing is open", () => undefined],
        ["the file belongs to no repository", () => world.window.opens(path.join(outside, "elsewhere.ts"))],
        ["Git is told to leave the file out", () => world.window.opens(path.join(root, ".env"))],
        ["it is one of Git's own files", () => world.window.opens(path.join(root, ".git/COMMIT_EDITMSG"))],
        ["an earlier version of the file is in front", () => world.window.opens(path.join(root, "src/parser.ts"), 1, { scheme: "git" })],
        ["it is no text", () => world.window.opensSomethingElse("preview")],
    ])("names no file if %s, but the repository", async (_what, happens) => {
        installGit(world, [repository(root, { remotes, ignores: [".env"] })]);
        happens();
        expect(await workspaceReport()).toEqual({ pages: [], file: null, repositories: [NAME] });
    });

    it("is empty if the repository has no name that means anything elsewhere", async () => {
        installGit(world, [repository(root, { remotes: { origin: "/Users/somebody/parser" } })]);
        world.window.opens(path.join(root, "src/parser.ts"));
        expect(await workspaceReport()).toEqual(EMPTY);
    });

    it("is empty without Git, and where Git is switched off", async () => {
        world.window.opens(path.join(root, "src/parser.ts"));
        expect(await workspaceReport()).toEqual(EMPTY);
        installGit(world, [repository(root, { remotes })], { enabled: false });
        expect(await workspaceReport()).toEqual(EMPTY);
    });

    it("names every repository that is open once, and each before any is named a second time", async () => {
        const fork = { fork: "git@github.com:me/parser.git", origin: `https://${NAME}` };
        installGit(world, [
            repository(root, { remotes: fork }), repository("/other", { remotes: { origin: "https://github.com/else/tool" } }),
            repository("/copy", { remotes: { origin: `git@${NAME.replace("/", ":")}.git` } }), repository("/nameless"),
        ]);
        expect((await workspaceReport()).repositories).toEqual([NAME, "github.com/else/tool", "github.com/me/parser"]);
    });

    it("names as many repositories as Cortex takes", async () => {
        installGit(world, Array.from({ length: 30 }, (_, n) =>
            repository(`/tool-${n}`, { remotes: { origin: `https://github.com/somebody/tool-${n}`, fork: `https://github.com/me/tool-${n}` } })));
        const names = (await workspaceReport()).repositories ?? [];
        expect(names).toEqual(Array.from({ length: 20 }, (_, n) => `github.com/somebody/tool-${n}`));
    });

    it.each([["none is checked out", {}], ["nothing was ever committed", undefined]])("has no branch while %s", async (_what, HEAD) => {
        const { state, ...rest } = repository(root, { remotes });
        installGit(world, [{ ...rest, state: { ...state, HEAD } }]);
        world.window.opens(path.join(root, "src/parser.ts"));
        expect((await workspaceReport()).file).toMatchObject({ branch: "" });
    });

    it("waits until Git has looked around, and not a moment longer", async () => {
        // No time passes here, so nothing may wait for it.
        vi.useFakeTimers();
        const git = installGit(world, [repository(root, { remotes })], { ready: false });
        world.window.opens(path.join(root, "src/parser.ts"));
        const first = workspaceReport();
        await vi.waitUntil(() => git.listeners > 0);
        git.finish();
        expect((await first).file).toMatchObject({ path: "src/parser.ts" });
        expect(vi.getTimerCount()).toBe(0);
        expect((await workspaceReport()).file).toMatchObject({ path: "src/parser.ts" });
    });

    it("does not wait for that for ever", async () => {
        vi.useFakeTimers();
        const git = installGit(world, [repository(root, { remotes })], { ready: false });
        world.window.opens(path.join(root, "src/parser.ts"));
        const report = workspaceReport();
        await vi.advanceTimersByTimeAsync(2_900);
        expect(git.listeners).toBeGreaterThan(0);
        await vi.advanceTimersByTimeAsync(100);
        expect(await report).toEqual(EMPTY);
        expect(git.listeners).toBe(0);
    });

    it("means the innermost repository, where one lies in another", async () => {
        mkdirSync(path.join(root, "vendor/tool"), { recursive: true });
        writeFileSync(path.join(root, "vendor/tool/main.ts"), "\n");
        const inner = repository(path.join(root, "vendor/tool"), { remotes: { origin: "https://github.com/else/tool" } });
        for (const order of [[repository(root, { remotes }), inner], [inner, repository(root, { remotes })]]) {
            installGit(world, order);
            world.window.opens(path.join(root, "vendor/tool/main.ts"));
            expect((await workspaceReport()).file).toMatchObject({ repository: "github.com/else/tool", path: "main.ts" });
        }
    });

    it("is about the file also if another repository is gone from the disk", async () => {
        installGit(world, [repository(path.join(outside, "gone"), { remotes }), repository(root, { remotes })]);
        world.window.opens(path.join(root, "src/parser.ts"));
        expect((await workspaceReport()).file).toMatchObject({ path: "src/parser.ts" });
    });

    it("says nothing of a link that leads out of the repository", async () => {
        symlinkSync(path.join(outside, "elsewhere.ts"), path.join(root, "link.ts"));
        installGit(world, [repository(root, { remotes })]);
        world.window.opens(path.join(root, "link.ts"));
        expect((await workspaceReport()).file).toBeNull();
    });
});
