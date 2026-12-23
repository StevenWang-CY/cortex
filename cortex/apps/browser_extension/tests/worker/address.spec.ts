import { describe, expect, it } from "vitest";
import { mayBeSameSite, nameOf, onTheWeb } from "../../worker/address";

describe("whether two pages may belong to one site", () => {
    it.each([
        ["https://docs.example.org/split", "https://docs.example.org/en/latest/split.html", true], ["https://example.org/", "http://www.example.org/a", true],
        ["https://docs.example.org/", "https://blog.example.org/", true], ["https://example.org/", "https://example.net/", false],
        ["https://example.org/", "https://example.org.evil.test/", false], ["chrome://newtab/", "https://example.org/", false],
        // What is not on the web belongs to no site, and so not to the same one either.
        ["chrome://newtab/", "chrome://settings/", false], [undefined, undefined, false], ["about:blank", "file:///a", false],
    ])("%s and %s: %s", (one, other, same) => { expect(mayBeSameSite(one, other)).toBe(same); });
});

describe("the name of a page", () => {
    it.each([
        ["https://www.youtube.com/watch?v=abc&t=5&list=x", "https://youtube.com/watch?v=abc"], ["https://youtu.be/abc?t=5", "https://youtube.com/watch?v=abc"],
        ["https://m.youtube.com/watch?v=abc", "https://youtube.com/watch?v=abc"], ["https://www.youtube.com/feed/history/", "https://youtube.com/feed/history"],
        // Here the part of a video stands behind the question mark.
        ["https://www.bilibili.com/video/BV1/?p=2", "https://bilibili.com/video/BV1?p=2"],
        ["https://example.org/a/?utm=1#part", "https://example.org/a"], ["not an address", "not an address"],
    ])("%s: %s", (address, name) => { expect(nameOf(address)).toBe(name); });
});

it("knows what is on the web", () => {
    expect(["https://a.test/", "http://a.test/", "file:///a", "chrome://a/", "", undefined].map((address) => onTheWeb(address) !== null)).toEqual([true, true, false, false, false, false]);
});
