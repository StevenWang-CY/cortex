/**
 * Tells Cortex which LeetCode problem somebody is at, and how their submissions
 * were judged, so that it can offer a page about the method when they need one. It
 * shows nothing on the page, and reads neither their code nor how they write it.
 *
 * A verdict counts only if it follows a submission: a press on Submit, or on the keys
 * that LeetCode has for it. The list of earlier submissions is full of verdicts, and so
 * is a test run.
 */
import type { SubmissionResult } from "@shared/generated/cortex_schemas";
import { type Problem, tell } from "../between/messages";
import { Clock, isAlone } from "./clock";

const SAY_MS = 10_000;
/** While a submission is being judged. */
const LOOK_MS = 500;
/** After that nobody waits for a verdict any more. */
const JUDGED_S = 120;

// LeetCode does not say what its page is made of, and lets no program look at it. If one
// of these does not fit any more, nothing is counted, and Cortex has nothing to say.
const TITLE = ".text-title-large a, [data-cy='question-title'], div[class*='title'] a, h4[class*='title']";
const TAGS = "a[href*='/tag/'], a[class*='topic-tag']";
const SUBMIT = "[data-e2e-locator='console-submit-button'], [data-cy='submit-code-btn']";
const EDITOR = ".monaco-editor";
const RESULTS = "[data-e2e-locator='submission-result'], [data-e2e-locator='console-result'], [data-cy='submission-result'], div[class*='result'], span[class*='status'], [class*='submission']";

/** The last one is a word that Cortex does not have. It counts, but cannot be quoted. */
type Verdict = SubmissionResult | "Output Limit Exceeded";

const VERDICTS: readonly (readonly [RegExp, Verdict])[] = [
    [/wrong answer/i, "Wrong Answer"],
    [/runtime error/i, "Runtime Error"],
    [/time limit/i, "Time Limit Exceeded"],
    [/memory limit/i, "Memory Limit Exceeded"],
    [/output limit/i, "Output Limit Exceeded"],
    [/compil(?:e|ation) error/i, "Compile Error"],
    // The page also says how many people were accepted so far.
    [/^accepted(?:$|\s*\d+\s*\/\s*\d+\s*testcases)/i, "Accepted"],
];
/** What does not compile was never tried, so it is no failed attempt. */
const NO_FAILURE: ReadonlySet<Verdict> = new Set(["Accepted", "Compile Error"]);

export class Observer {
    /** The problem that is open, and since when. */
    private id = "";
    private since = 0;
    private wrong = 0;
    private last: SubmissionResult | null = null;
    private accepted = false;
    private submit: Element | null = null;
    /** The verdicts on the page that are about earlier submissions. */
    private old: Set<Verdict> = new Set();
    private readonly clock = new Clock(SAY_MS, () => { this.say(); });
    private readonly judging = new Clock(LOOK_MS, () => { this.look(); });

    start(): void {
        // One page shows one problem after the other without loading anew.
        navigation.addEventListener("currententrychange", () => { if (idOf(location) !== this.id) this.arrive(); });
        // The editor on the page keeps its keys to itself, so they have to be heard before it hears them.
        addEventListener("keydown", (event) => { if (submits(event)) this.submitted(); }, { capture: true, passive: true });
        this.arrive();
    }

    private arrive(): void {
        this.judging.stop();
        this.clock.stop();
        if (isAlone()) return;
        this.id = idOf(location);
        if (!this.id) return;
        this.listen();
        this.begin();
    }

    private begin(): void {
        this.since = Date.now();
        this.wrong = 0;
        this.last = null;
        this.accepted = false;
        this.clock.start();
    }

    private say(): void {
        // The page may have made itself another button since.
        this.listen();
        const problem: Problem = {
            id: this.id,
            title: textOf(document.querySelector(TITLE)),
            tags: [...new Set([...document.querySelectorAll(TAGS)].map(textOf))].filter(Boolean),
            wrong: this.wrong, last: this.last, accepted: this.accepted,
        };
        const { since } = this;
        // What Cortex does not take happened while it was paused, or before everything was erased. So the attempt begins anew.
        void tell({ type: "problem", problem, seconds: Math.round(this.clock.seconds), since })
            .then((taken) => { if (!taken && !isAlone() && since === this.since) this.begin(); });
    }

    // -- submissions -----------------------------------------------------------------

    /** Of everything somebody clicks here, only this button is heard. */
    private listen(): void {
        const submit = document.querySelector(SUBMIT);
        if (submit === this.submit) return;
        this.submit = submit;
        submit?.addEventListener("click", () => { this.submitted(); });
    }

    private submitted(): void {
        if (isAlone() || !this.id) return;
        this.old = verdicts();
        this.judging.start();
    }

    /** What stood there before was about an earlier submission. When it has gone and comes back, it is about this one. */
    private look(): void {
        const now = verdicts();
        const [verdict] = [...now].filter((one) => !this.old.has(one));
        this.old = new Set([...this.old].filter((one) => now.has(one)));
        if (!verdict && this.judging.seconds < JUDGED_S) return;
        this.judging.stop();
        if (!verdict) return;
        this.last = verdict === "Output Limit Exceeded" ? null : verdict;
        if (verdict === "Accepted") this.accepted = true;
        if (!NO_FAILURE.has(verdict)) this.wrong += 1;
        this.say();
    }
}

/** Command-Return or Control-Return, unless they are writing something else than code. No other key is looked at. */
function submits({ key, metaKey, ctrlKey, repeat, target }: KeyboardEvent): boolean {
    if (key !== "Enter" || !(metaKey || ctrlKey) || repeat) return false;
    const field = target instanceof Element ? target.closest("input, textarea, [contenteditable='true']") : null;
    return !field || field.closest(EDITOR) !== null;
}

/** A problem's name in the address, or nothing. */
function idOf({ pathname }: Pick<Location, "pathname">): string {
    return /^\/problems\/([\w-]+)/.exec(pathname)?.[1] ?? "";
}

function verdicts(): Set<Verdict> {
    const found = new Set<Verdict>();
    for (const element of document.querySelectorAll(RESULTS)) {
        // A verdict is a short line. What contains the whole page is none.
        const text = textOf(element);
        if (text.length > 200) continue;
        const verdict = VERDICTS.find(([words]) => words.test(text))?.[1];
        if (verdict) found.add(verdict);
    }
    return found;
}

function textOf(element: Element | null): string {
    return element?.textContent?.trim() ?? "";
}

if (!chrome.extension.inIncognitoContext) new Observer().start();
