/**
 * Tells Cortex which LeetCode problem somebody is at, and how their submissions
 * were judged, so that it can offer a page about the method when they need one. It
 * shows nothing on the page, and reads neither their code nor how they write it.
 *
 * A verdict counts only if it follows a press on Submit. The list of earlier
 * submissions is full of verdicts, and so is a test run.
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
const RESULTS = "[data-e2e-locator='submission-result'], [data-e2e-locator='console-result'], [data-cy='submission-result'], div[class*='result'], span[class*='status'], [class*='submission']";

const VERDICTS: readonly (readonly [RegExp, SubmissionResult])[] = [
    [/wrong answer/i, "Wrong Answer"],
    [/runtime error/i, "Runtime Error"],
    [/time limit/i, "Time Limit Exceeded"],
    [/memory limit/i, "Memory Limit Exceeded"],
    [/compil(?:e|ation) error/i, "Compile Error"],
    // The page also says how many people were accepted so far.
    [/^accepted(?:$|\s*\d+\s*\/\s*\d+\s*testcases)/i, "Accepted"],
];

export class Observer {
    /** The problem that is open, and since when. */
    private id = "";
    private since = 0;
    private wrong = 0;
    private last: SubmissionResult | null = null;
    private accepted = false;
    private submit: Element | null = null;
    /** The verdicts on the page that are about earlier submissions. */
    private old: Set<SubmissionResult> = new Set();
    private readonly clock = new Clock(SAY_MS, () => { this.say(); });
    private readonly judging = new Clock(LOOK_MS, () => { this.look(); });

    start(): void {
        // One page shows one problem after the other without loading anew.
        navigation.addEventListener("currententrychange", () => { if (idOf(location) !== this.id) this.arrive(); });
        this.arrive();
    }

    private arrive(): void {
        this.judging.stop();
        this.clock.stop();
        if (isAlone()) return;
        this.id = idOf(location);
        this.since = Date.now();
        this.wrong = 0;
        this.last = null;
        this.accepted = false;
        if (!this.id) return;
        this.listen();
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
        void tell({ type: "problem", problem, seconds: Math.round(this.clock.seconds), since: this.since });
    }

    // -- submissions -----------------------------------------------------------------

    /** Of everything somebody presses here, only this button is heard. */
    private listen(): void {
        const submit = document.querySelector(SUBMIT);
        if (submit === this.submit) return;
        this.submit = submit;
        submit?.addEventListener("click", () => {
            this.old = verdicts();
            this.judging.start();
        });
    }

    /** What stood there before was about an earlier submission. When it has gone and comes back, it is about this one. */
    private look(): void {
        const now = verdicts();
        const [verdict] = [...now].filter((one) => !this.old.has(one));
        this.old = new Set([...this.old].filter((one) => now.has(one)));
        if (!verdict && this.judging.seconds < JUDGED_S) return;
        this.judging.stop();
        if (!verdict) return;
        this.last = verdict;
        if (verdict === "Accepted") this.accepted = true;
        if (verdict === "Wrong Answer" || verdict === "Runtime Error") this.wrong += 1;
        this.say();
    }
}

/** A problem's name in the address, or nothing. */
function idOf({ pathname }: Pick<Location, "pathname">): string {
    return /^\/problems\/([\w-]+)/.exec(pathname)?.[1] ?? "";
}

function verdicts(): Set<SubmissionResult> {
    const found = new Set<SubmissionResult>();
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
