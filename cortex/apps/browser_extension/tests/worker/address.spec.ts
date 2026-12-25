import { createHash } from "node:crypto";
import { describe, expect, it } from "vitest";
import { digestOf, domainOf, nameOf, onTheWeb, pageOf } from "../../worker/address";

describe("the domain of a page, which all pages of one site have in common", () => {
    it.each([
        ["https://docs.example.org/split", "example.org"], ["http://www.example.org:8080/a?b#c", "example.org"], ["https://example.org.evil.test/", "evil.test"],
        ["https://localhost/", "localhost"],
        // What is not on the web belongs to no site.
        ["chrome://newtab/", null], ["about:blank", null], ["file:///a", null], ["", null], [undefined, null],
    ])("%s: %s", (address, domain) => { expect(domainOf(address)).toBe(domain); });
});

describe("a page", () => {
    it.each([
        ["https://example.org/a#one", "https://example.org/a#two", true], ["https://example.org/a#", "https://example.org/a", true], ["https://example.org", "https://example.org/", true],
        ["https://example.org/a?b=1", "https://example.org/a?b=2", false], ["https://example.org/a", "https://example.org/a/", false],
    ])("%s and %s are the same: %s", async (one, other, same) => {
        expect([pageOf(one) === pageOf(other), await digestOf(one) === await digestOf(other)]).toEqual([same, same]);
    });

    it("is known again by sixteen digits, as Cortex works them out for itself", async () => {
        expect(await digestOf("https://example.org/a#part")).toBe(createHash("sha256").update("https://example.org/a").digest("hex").slice(0, 16));
        expect(await digestOf(undefined)).toBe("");
    });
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
