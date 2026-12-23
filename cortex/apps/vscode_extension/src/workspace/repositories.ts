/**
 * The Git repositories that are open in this window, under names that mean the
 * same on every Mac.
 */
import { promises as fs } from "node:fs";
import path from "node:path";
import * as vscode from "vscode";
import { below, type Problem, wayTo, within } from "./files";

/** The part of VS Code's own Git extension that is used here. */
interface GitExtension {
    readonly enabled: boolean;
    getAPI(version: 1): Git;
}

interface Git {
    readonly state: "uninitialized" | "initialized";
    readonly onDidChangeState: vscode.Event<Git["state"]>;
    readonly repositories: readonly Repository[];
}

export interface Repository {
    readonly rootUri: vscode.Uri;
    readonly state: {
        /** Without a name while no branch is checked out. */
        readonly HEAD: { readonly name?: string } | undefined;
        readonly remotes: readonly { readonly name: string; readonly fetchUrl?: string; readonly pushUrl?: string }[];
    };
    /** Which of these files Git is told to leave out. */
    checkIgnore(files: string[]): Promise<Set<string>>;
}

/** Git needs a moment to look around after the window has opened, but not longer. */
const PATIENCE_MS = 3_000;
const LONGEST_NAME = 200;
const AZURE = "dev.azure.com";
/** The same servers, for those whose network lets only some connections out. */
const OTHER_DOORS: Readonly<Record<string, string>> = {
    "www.github.com": "github.com",
    "ssh.github.com": "github.com",
    "altssh.gitlab.com": "gitlab.com",
    "altssh.bitbucket.org": "bitbucket.org",
    "ssh.dev.azure.com": AZURE,
};

export async function openRepositories(): Promise<readonly Repository[]> {
    const extension = vscode.extensions.getExtension<GitExtension>("vscode.git");
    if (!extension) return [];
    const exported = await extension.activate();
    if (!exported.enabled) return [];
    const git = exported.getAPI(1);
    if (git.state !== "initialized") await hasLooked(git);
    return git.repositories;
}

function hasLooked(git: Git): Promise<void> {
    return new Promise((resolve) => {
        const done = (): void => {
            clearTimeout(late);
            listening.dispose();
            resolve();
        };
        const late = setTimeout(done, PATIENCE_MS);
        const listening = git.onDidChangeState(done);
    });
}

// -- names -------------------------------------------------------------------------

/**
 * What a repository is called everywhere, "github.com/owner/name", from the
 * address of a remote. Null if the address is a place on this Mac: that means
 * nothing on another one, and is nobody's business.
 *
 * Who signs in, with what, and through which door is not part of the name.
 */
export function nameOf(address: string): string | null {
    const [door, where] = hostAndPath(address.trim().toLowerCase());
    const host = OTHER_DOORS[door] ?? door;
    const rest = plain(host, where.replace(/^\/+/, "").replace(/\/+$/, "").replace(/\.git$/, ""));
    const isHere = /^(localhost|127\.\d+\.\d+\.\d+|\[::1\])$/.test(host);
    const name = `${host}/${rest}`;
    return host && rest && !isHere && name.length <= LONGEST_NAME ? name : null;
}

/** The path without what only one of the ways to a server has in it: https or ssh. */
function plain(host: string, where: string): string {
    // Bitbucket on a server of one's own: "scm/team/tool" and "team/tool".
    if (host !== AZURE) return where.replace(/^scm\//, "");
    // "owner/project/_git/tool" and "v3/owner/project/tool". A project's first repository is named after it, and may leave that out.
    return where.replace(/^v3\//, "").replace(/^([^/]+)\/_git\/([^/]+)$/, "$1/$2/$2").replace("/_git/", "/");
}

function hostAndPath(address: string): readonly [host: string, path: string] {
    if (/^(https?|ssh|git|git\+ssh):\/\//.test(address)) {
        const url = URL.parse(address);
        return url ? [url.hostname, url.pathname] : ["", ""];
    }
    // The way ssh writes it: "git@github.com:owner/name.git". One letter before the colon is a disk, two colons call a program.
    const [, host = "", where = ""] = /^(?:[^@/:\s]+@)?([^@/:\s]{2,}):(?!\/\/|:)(.+)$/.exec(address) ?? [];
    return [host, where];
}

/** Every name of a repository, the one it was cloned from first. */
export function namesOf({ state: { remotes } }: Repository): string[] {
    const cloned = [...remotes].sort((one, other) => Number(other.name === "origin") - Number(one.name === "origin"));
    const names = cloned.flatMap(({ fetchUrl, pushUrl }) => [fetchUrl, pushUrl]).map((address) => address && nameOf(address));
    return [...new Set(names)].filter((name): name is string => !!name);
}

// -- files -------------------------------------------------------------------------

/** The file this path means in the open repository of this name, or why there is none. */
export async function fileIn(repository: string, relative: string): Promise<string | Problem> {
    const wanted = repository.toLowerCase();
    const open = (await openRepositories()).filter((one) => namesOf(one).includes(wanted));
    let problem: Problem = { code: "not_open_here", detail: "VS Code does not have that repository open" };
    // One repository can be open twice, with another branch in each folder.
    for (const { rootUri: { fsPath: root } } of open) {
        const found = await within(root, path.join(root, relative));
        if (typeof found === "string") return asOpened(root, found);
        problem = found;
    }
    return problem;
}

/** The same file under the path the window knows it by. A folder can be opened through a link, and Git knows only where it really is. */
async function asOpened(root: string, file: string): Promise<string> {
    const real = path.join(await realOf(root), path.relative(root, file));
    for (const { uri } of vscode.workspace.workspaceFolders ?? []) {
        const way = wayTo(await realOf(uri.fsPath), real);
        if (way !== null) return path.join(uri.fsPath, way);
    }
    return file;
}

function realOf(folder: string): Promise<string> {
    return fs.realpath(folder).catch(() => folder);
}

/** A file in an open repository, and its path in there. */
export interface Tracked {
    readonly repository: Repository;
    readonly path: string;
}

/** Whether Git is told to leave this file out. Then it is on no other Mac, and may well be a secret. */
export async function isLeftOut({ repository, path: relative }: Tracked): Promise<boolean> {
    return (await repository.checkIgnore([path.join(repository.rootUri.fsPath, relative)])).size > 0;
}

/** Where a file belongs, if that is an open repository. Of two that lie in each other, the inner one has it. */
export async function repositoryOf(file: string): Promise<Tracked | null> {
    let inner: Tracked | null = null;
    for (const repository of await openRepositories()) {
        const relative = await below(repository.rootUri.fsPath, file).catch(() => null);
        if (relative !== null && (!inner || relative.length < inner.path.length)) inner = { repository, path: relative };
    }
    return inner;
}
