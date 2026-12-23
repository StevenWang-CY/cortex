/** What the extension may do, and where it is. */
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
import { SITES, siteAt } from "../../contents/sites";
import manifest from "../../manifest.json";
import { ID } from "../support/chrome";

it("asks for what it uses, and for nothing on any site", () => {
    expect(manifest.permissions).toEqual(["alarms", "nativeMessaging", "storage", "tabs", "webNavigation"]);
    expect(manifest).not.toHaveProperty("host_permissions");
    expect(manifest).not.toHaveProperty("optional_host_permissions");
    expect(manifest).not.toHaveProperty("web_accessible_resources");
});

it("keeps the name the app has introduced itself to", () => {
    // Chrome makes the name out of the key: the first half of its digest, in the letters from a to p.
    const digest = createHash("sha256").update(Buffer.from(manifest.key, "base64")).digest("hex").slice(0, 32);
    expect([...digest].map((digit) => String.fromCharCode(97 + parseInt(digit, 16))).join("")).toBe(ID);
});

it("takes no key that macOS, Chrome or anybody else may have", () => {
    for (const command of Object.values(manifest.commands)) expect(command).not.toHaveProperty("suggested_key");
    expect(Object.keys(manifest.commands)).toEqual(["pause-cortex", "open-cortex"]);
});

it("reads along on fourteen learning sites and nowhere else, as the setup page says", () => {
    expect(manifest.content_scripts).toEqual([
        {
            js: ["reading.js"], run_at: "document_idle",
            matches: [
                "https://*.youtube.com/*", "https://*.bilibili.com/*", "https://*.coursera.org/*", "https://*.edx.org/*", "https://*.khanacademy.org/*",
                "https://*.udemy.com/*", "https://*.udacity.com/*", "https://*.hackerrank.com/*", "https://*.codeforces.com/*", "https://developer.mozilla.org/*",
                "https://*.readthedocs.io/*", "https://colab.research.google.com/*", "https://docs.google.com/presentation/*",
            ],
        },
        { js: ["leetcode.js"], run_at: "document_idle", matches: ["https://leetcode.com/problems/*", "https://leetcode.cn/problems/*"] },
    ]);
    expect(SITES.flatMap(({ hosts }) => hosts)).toEqual([
        "youtube.com", "bilibili.com", "coursera.org", "edx.org", "khanacademy.org", "udemy.com", "udacity.com", "hackerrank.com", "codeforces.com",
        "developer.mozilla.org", "readthedocs.io", "colab.research.google.com", "docs.google.com",
    ]);
    expect(readFileSync(new URL("../../pages/setup/page.tsx", import.meta.url), "utf8")).toContain("fourteen learning sites");
});

it.each([
    ["https://www.youtube.com/watch?v=1", "youtube"], ["https://www.bilibili.com/video/BV1", "bilibili"], ["https://www.coursera.org/learn/x/lecture/1", "coursera"],
    ["https://learning.edx.org/course/1", "edx"], ["https://www.khanacademy.org/math", "khan academy"], ["https://www.udemy.com/course/x/learn", "udemy"],
    ["https://learn.udacity.com/x", "udacity"], ["https://www.hackerrank.com/challenges/x/problem", "hackerrank"], ["https://codeforces.com/problemset/problem/1/A", "codeforces"],
    ["https://developer.mozilla.org/en-US/docs/Web", "mdn"], ["https://requests.readthedocs.io/en/latest/", "read the docs"],
    ["https://colab.research.google.com/drive/1", "colab"], ["https://docs.google.com/presentation/d/1/edit", "google slides"],
    ["https://www.youtube.com/feed/subscriptions", null], ["https://docs.google.com/document/d/1/edit", null], ["https://notyoutube.com/watch", null],
])("knows where it is: %s", (address, name) => {
    expect(siteAt(new URL(address) as unknown as Location)?.name ?? null).toBe(name);
});
