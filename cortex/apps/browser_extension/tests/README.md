# Tests of the browser extension

There are three kinds, and each has something it cannot see.

| Folder | What it runs in | What it cannot see |
| --- | --- | --- |
| `worker/` | the real worker in Node, with a Chrome and a Cortex made of memory (`support/chrome.ts`, `support/extension.ts`) | what Chrome really does. Whatever is assumed about it stands in `browser/facts.spec.ts` as a test of its own. |
| `pages/` | the real pages in a document made of memory | where things are, how large, and in which letters |
| `browser/` | Playwright's Chromium without a window: the extension as people have it, with a played Cortex, or a page by itself (`support/gallery.ts`) | what follows |

A fourth folder, `together/`, has no tests of its own. It is the browser of `cortex/tests/together`,
where the extension runs beside the real app and the real extension of the editor: `make together`.

```
pnpm test                                     # the first two
pnpm test:browser                             # the third, with a build of its own in build/test
SHOTS=folder pnpm test:browser gallery        # and a picture of every page in every state
CORTEX_TEST_PORT=29472 pnpm test:browser      # beside another copy of the repository that does the same
```

The build for tests speaks to other ports and to another native host, so no test can reach a
Cortex that somebody is using. The ports are 19472 and 19473. Two runs at once cannot share them, so
one of the two copies names another first port, and gets that and the one after it. The build writes
down which ones it has, and the tests listen there. So whoever starts a single one of them after that
need not name it again.

A change that can be seen needs a picture that somebody has looked at, by day and by night. A
rule needs a mistake that turns its test red.

## What no test here has seen

- **Whoever changes between two windows of the browser.** Without a screen, Chromium has none
  that is in front. That Cortex hears of it, and that a page in the other window counts as
  used, is only proved in memory.
- **A visit to a tab, once a page of ours was open in that window.** From then on Chromium takes
  the window for hidden, and leaves `lastAccessed` of its tabs as it is. So a test about visits
  opens the browser with `kept: true`, without the setup page. The worker does not rely on it
  alone: `tabs.onActivated` still tells.
- **The Chrome and the Edge that people have.** On a Mac no test starts them
  (`support/program.ts` says why). On Linux, `BROWSER` names one.
- **LeetCode and the other learning sites.** They are played by `support/web.ts`.
- **A screen reader.** What it would be told is checked: names, roles, and the one region in
  which news are read.
