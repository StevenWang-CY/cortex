/**
 * A LeetCode problem somebody is working on, as reported from its page: which
 * one it is, and how their submissions were judged. Nothing about their code.
 */
import type { LeetCodeContext, SubmissionResult } from "@shared/generated/cortex_schemas";
import type { Problem, Reading } from "../../between/messages";
import { cleanTitle } from "./clean";

const RESULTS: ReadonlySet<unknown> = new Set<SubmissionResult>([
    "Accepted", "Wrong Answer", "Runtime Error", "Time Limit Exceeded", "Memory Limit Exceeded", "Output Limit Exceeded", "Compile Error",
]);

/** It comes out of a web page, so nothing in it is believed unseen. */
export function readProblem(value: unknown): Problem | null {
    if (typeof value !== "object" || value === null) return null;
    const said = value as Readonly<Record<string, unknown>>;
    if (typeof said.id !== "string" || !/^[\w-]{1,120}$/.test(said.id)) return null;
    const wrong = typeof said.wrong === "number" && Number.isFinite(said.wrong) ? Math.min(1_000, Math.max(0, Math.floor(said.wrong))) : 0;
    return {
        id: said.id,
        title: cleanTitle(said.title),
        tags: Array.isArray(said.tags) ? said.tags.slice(0, 10).map((tag) => cleanTitle(tag, 40)).filter(Boolean) : [],
        wrong,
        last: RESULTS.has(said.last) ? said.last as SubmissionResult : null,
        accepted: said.accepted === true,
    };
}

/** The same in the words of Cortex. */
export function asContext({ id, title, tags, wrong, last, accepted }: Problem): LeetCodeContext {
    return { problem_id: id, title, tags: [...tags], wrong_answer_count: wrong, last_submission_result: last, accepted };
}

/** The same as a page to come back to. */
export function asReading({ id, title, accepted }: Problem, origin: string | undefined, seconds: number, since: number): Reading {
    return { site: "leetcode", what: "code_problem", title, url: `${origin ?? ""}/problems/${id}/`, place: { kind: "open" }, seconds, since, done: accepted };
}
