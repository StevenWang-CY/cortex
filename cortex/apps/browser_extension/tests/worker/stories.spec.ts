/** The stories in `contracts/participant/browser.json`, told to the whole worker over its line. */
import { afterEach, describe, expect, it, vi } from "vitest";
import contract from "../../../../../contracts/participant/browser.json";
import { play, type Stories } from "../../../../../packages/countermand/ts/test/vector-runner";
import { BrowserUnderTest, type Made } from "../support/subject";

const stories = contract as unknown as Stories;

afterEach(() => { vi.useRealTimers(); });

describe.each<Made>(["once the tab is there", "once it shows the page"])("if the worker dies %s,", (made) => {
    it.each(stories.stories)("$name", async (story) => {
        await play(stories, story, new BrowserUnderTest(stories.instance, stories.wall, made));
    });
});

it("are written for a browser", () => {
    expect(stories.surface).toBe("browser");
    expect(stories.stories.length).toBeGreaterThan(30);
});
