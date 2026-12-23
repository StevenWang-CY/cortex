import { describe, expect, it } from "vitest";
import { suggestionOf, verifyActionManifest } from "@shared/wire/manifest";
import browser from "../../../../contracts/participant/browser.json";
import editor from "../../../../contracts/participant/editor.json";
import { Stage } from "./stage";
import { movedTo, play, type Stories } from "./vector-runner";

describe.each([browser, editor] as unknown as Stories[])("the $surface stories", (stories) => {
    it.each(stories.stories)("$name", async (story) => {
        await play(stories, story, new Stage(stories));
    });

    it("ask for nothing that is not known here", async () => {
        const { actions } = await verifyActionManifest(stories.everything, stories.wall);
        expect([...actions.values()].map((action) => suggestionOf(action).action_type)).toEqual([...actions.keys()]);
    });

    it("are the same in another folder", async () => {
        const moved = await movedTo("/private/tmp/somewhere/else", stories);
        for (const story of moved.stories) await play(moved, story, new Stage(moved));
        const target = JSON.stringify(moved.frames.do).includes("/private/tmp/somewhere/else/target.ts");
        expect(target).toBe(stories.surface === "editor");
    });
});
