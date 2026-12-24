/**
 * What is open in this browser, for Cortex to understand what somebody is at:
 * titles and the names of sites. Never what a page says, never an address
 * beyond its site, of letters, money and health no more than that such a page
 * is there, and nothing at all about private windows.
 */
import type { BrowserContext, TabInfo } from "@shared/generated/cortex_schemas";
import { digestOf, onTheWeb, parse } from "../address";
import { cleanTitle, isPersonal, titleOf } from "./clean";
import { kindOf } from "./kinds";

type Tab = chrome.tabs.Tab;

const LONGEST_SUBJECT = 100;

/** Names a tab so that it can be found again: a number alone may belong to another page by then. */
type Named = TabInfo & { readonly page: string };

export async function context(now: number): Promise<BrowserContext> {
    const [open, [front]] = await Promise.all([
        chrome.tabs.query({}),
        // Every window has a tab in front. This is the one of the window used last.
        chrome.tabs.query({ active: true, lastFocusedWindow: true }),
    ]);
    const tabs = await Promise.all(open.filter((tab) => !tab.incognito).map(async (tab) => ({ ...await describe(tab), last_activated_ago_seconds: ageOf(tab, now) })));
    const active = tabs.find((tab) => tab.tab_id === front?.id);
    const kinds: Record<string, number> = {};
    for (const { tab_type: kind = "other" } of tabs) kinds[kind] = (kinds[kind] ?? 0) + 1;
    return {
        active_tab_title: active?.title ?? "",
        active_tab_url: active?.url ?? "",
        all_tabs: tabs,
        tab_type_classification: kinds,
    };
}

/** What Cortex may know of a tab, wherever it is told about it. */
export async function describe(tab: Tab): Promise<Named> {
    const { id = -1, url, active } = tab, about = { tab_id: id, page: await digestOf(url), is_active: active };
    if (isPersonal(url)) return { ...about, title: "", url: "", tab_type: "other", topic_hint: "" };
    const site = onTheWeb(url);
    return { ...about, title: titleOf(tab) || (site?.hostname ?? ""), url: site?.origin ?? "", tab_type: kindOf(url), topic_hint: subjectOf(tab) };
}

/** For how many seconds it has not been in front. */
function ageOf({ lastAccessed }: Tab, now: number): number | null {
    return lastAccessed === undefined ? null : Math.max(0, Math.floor((now - lastAccessed) / 1_000));
}

/** What it is about, where the title says so and the site's name does not: a search, a video, a conversation. */
function subjectOf(tab: Tab): string {
    const title = titleOf(tab).slice(0, LONGEST_SUBJECT);
    switch (kindOf(tab.url)) {
        case "reference": return cleanTitle(parse(tab.url)?.searchParams.get("q"), LONGEST_SUBJECT);
        case "ai_assistant": return title.replace(/\s*[-–—|]\s*(?:Gemini|ChatGPT|Claude|Copilot|Perplexity|Phind|Poe).*$/i, "");
        case "video": return title.replace(/\s*[-–—|]\s*(?:YouTube|Vimeo).*$/i, "");
        default: return "";
    }
}
