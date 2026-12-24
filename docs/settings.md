# Settings

<!-- Written by `python -m cortex.scripts.sync_config_docs --apply`. Do not edit it by hand. -->

What you can choose in the window of Cortex needs none of this. Here is what lies below that, for
whoever runs Cortex from source, builds it, or looks for a mistake.

A setting is an environment variable, or a line in a file:

```sh
CORTEX_INTERVENTION__UNDO_MINUTES=10
```

The app reads `~/Library/Application Support/Cortex/.env`. From source, Cortex reads `.env` and then
`.env.local` in the folder in which it is started. A variable goes before the files, and what somebody
has chosen in the window goes before both. All of it is read once, at the start.
[`cortex/.env.example`](../cortex/.env.example) has every line, ready to be copied.

## Claude

| Setting | Without it | What it is |
| --- | --- | --- |
| `CORTEX_LLM__PROVIDER` | `direct` | Through whom Claude is asked: Anthropic itself (`direct`), Amazon Bedrock or Google Vertex AI. One of `direct`, `bedrock`, `vertex`. |
| `CORTEX_LLM__BEDROCK__AWS_REGION` | `us-east-2` | The region that is asked. If it is in the United States, a request is worked on there. From any other, Amazon works on it wherever there is room, all over the world. |
| `CORTEX_LLM__GOOGLE_REGION` | `global` | Where Google works on a request: wherever there is room, in the United States or in the European Union. One of `global`, `us`, `eu`. |
| `CORTEX_LLM__GOOGLE_PROJECT` |  | Which project pays at Google. Empty: the one that the sign-in on this Mac names. |
| `CORTEX_LLM__PRIVACY__PLANNER_MODE` | `no_llm` | With `external_redacted` Claude can be asked about an error or a hard problem, if the next one is on as well. One of `no_llm`, `external_redacted`. |
| `CORTEX_LLM__PRIVACY__EXTERNAL_CONTEXT_ENABLED` | `false` | Something may leave this Mac for that. In the window one switch sets both. |
| `CORTEX_LLM__PRIVACY__CONSENT_REVISION` |  | Which list of what may go somebody has agreed to. Today that is `context-disclosure-v1`. |
| `CORTEX_LLM__PRIVACY__PREVIEW_TTL_SECONDS` | `600` | So many seconds a request that was shown can be sent. From 15 to 600. |
| `CORTEX_LLM__PRIVACY__PROVIDER_RETENTION_MODE` | `unverified` | What you have agreed with whoever receives the requests. Cortex can check none of it, and says so where it repeats it. One of `unverified`, `provider_default`, `zero_data_retention_contract`. |
| `CORTEX_LLM__USE_KEYCHAIN` | `true` | Look for the key in the Keychain. Without it, only a key in the environment counts, which is meant for those who develop. |
| `CORTEX_LLM__MODEL_DEFAULT` | `claude-sonnet-5-6` | The model that writes suggestions. `claude-opus-5-6` can be asked only where whatever is sent may be kept for 30 days: Anthropic refuses it to an organization that has agreed otherwise, Amazon until the account allows `aws_review`, and Google until the project shares it with Anthropic. One of `claude-sonnet-5-6`, `claude-opus-5-6`, `claude-haiku-5-5`. |
| `CORTEX_LLM__DAILY_COST_BUDGET_USD` | `1.5` | What Claude may cost in any 24 hours. At this limit the rules write for themselves. 0 is no limit. |

## Suggestions

| Setting | Without it | What it is |
| --- | --- | --- |
| `CORTEX_INTERVENTION__EXECUTION_MODE` | `authorized` | With `authorized` a press does exactly what stands on the button. With `suggest_only` it does nothing. One of `suggest_only`, `authorized`. |
| `CORTEX_INTERVENTION__UNDO_MINUTES` | `5` | So many minutes somebody can take back what they agreed to. From 1 to 60. |
| `CORTEX_INTERVENTION__MAX_INTERVENTIONS_PER_HOUR` | `2` | So many suggestions at most in any hour. More than six count as six. At least 1. |
| `CORTEX_INTERVENTION__OFFER_BREAKS` | `now and then` | `now and then` is once a day, after long work and at a good moment. `every` is after as many minutes of work as the next one says. One of `now and then`, `every`, `never`. |
| `CORTEX_INTERVENTION__BREAK_AFTER_MINUTES` | `50` | After how many minutes of work, if it is `every`. From 15 to 180. |

## The two ports

| Setting | Without it | What it is |
| --- | --- | --- |
| `CORTEX_API__HOST` | `127.0.0.1` | Where both listen. Nobody outside this Mac is to reach them. |
| `CORTEX_API__PORT` | `9472` | For HTTP. |
| `CORTEX_API__WS_PORT` | `9473` | For the WebSocket. The extension of the browser knows these two numbers and no others. That of the editor has a setting for another. |
| `CORTEX_API__EXPOSE_API_DOCS` | `false` | Serve `/docs`, `/redoc` and `/openapi.json`. They ask for no key, so any program of this Mac can then read what can be asked of Cortex. |

## What is kept

| Setting | Without it | What it is |
| --- | --- | --- |
| `CORTEX_STORAGE__PATH` | `./storage` | The folder of all of it. The app has it in `~/Library/Application Support/Cortex/Data`. |
| `CORTEX_STORAGE__SQLITE_FILENAME` | `cortex.sqlite3` | What the database is called. It is always in that folder. |
| `CORTEX_STORAGE__SQLITE_BUSY_TIMEOUT_MS` | `5000` | So many milliseconds somebody waits who finds the database locked. From 1 to 60,000. |
| `CORTEX_STORAGE__BACKUP_RETENTION_COUNT` | `3` | Copies of the database, one from before each change of its form. From 1 to 20. |
| `CORTEX_STORAGE__SESSION_RETENTION_DAYS` | `180` | For how many days your days and sessions are kept, and any copy of them that Cortex has made before an update. From 1 to 3,650. |
| `CORTEX_STORAGE__ERROR_RETENTION_DAYS` | `90` | The same for suggestions, and for what a study writes. From 1 to 3,650. |
| `CORTEX_STORAGE__MAX_TOTAL_SIZE_MB` | `500` | So much all sessions may take. If a new one does not fit, the oldest go. |

## Linked Macs

| Setting | Without it | What it is |
| --- | --- | --- |
| `CORTEX_LINK__ENABLED` | `true` | Whether this Mac may be linked to others at all. If not, it opens no connection for it, and goes by its own limits. |

## The log

| Setting | Without it | What it is |
| --- | --- | --- |
| `CORTEX_LOGGING__LEVEL` | `INFO` | Whatever is less important than this is not written. One of `DEBUG`, `INFO`, `WARNING`, `ERROR`. |
| `CORTEX_LOGGING__FORMAT` | `text` | One line for each event, for people or for programs. One of `text`, `json`. |

## A study

| Setting | Without it | What it is |
| --- | --- | --- |
| `CORTEX_EVAL__POLICY` | `deterministic` | `research_randomized` is the study. One of `deterministic`, `research_randomized`. |
| `CORTEX_EVAL__OUTCOME__REWARD_WINDOW_SECONDS` | `300` | So many seconds after a decision is looked at what came of it. From 30 to 86,400. |
| `CORTEX_EVAL__RESEARCH__ENABLED` | `false` | The study runs. It needs the next four as well. |
| `CORTEX_EVAL__RESEARCH__STUDY_ID` |  | What it is called. |
| `CORTEX_EVAL__RESEARCH__STUDY_EPOCH` |  | Which run of it this is. Whatever is set here holds for all of that run. |
| `CORTEX_EVAL__RESEARCH__CONSENT_VERSION` |  | Which text those who take part have agreed to. |
| `CORTEX_EVAL__RESEARCH__SEED_HEX` |  | 64 small hexadecimal digits. Whoever has them can draw every decision again. |
| `CORTEX_EVAL__RESEARCH__BOOTSTRAP_SAMPLES` | `1000` | How often the report draws to find an interval. From 200 to 100,000. |
| `CORTEX_EVAL__RESEARCH__ANALYSIS_SEED` | `0` | With the same number the report comes out the same. |
| `CORTEX_EVAL__RESEARCH__ELIGIBILITY_RULE` |  | When there is something to decide. It is written beside every decision. “Eligible when a rule has noticed something that has a step and was not shown within the last four hours.” |
| `CORTEX_EVAL__RESEARCH__AVAILABILITY_RULE` |  | When it can be decided. “Available when suggestions are switched on, somebody is present, the reason is neither switched off nor silent, nothing else is offered, the moment is a good one, and nothing speaks against it: no pause, quiet hours, hands at work, call or slides, ten minutes since the last one, and the limit of the hour is not reached.” |
| `CORTEX_EVAL__RESEARCH__MISSING_OUTCOME_RULE` |  | What becomes of a decision if nobody knows what came of it. “Retain the decision point, mark the proximal outcome censored, and exclude it from the complete-case primary analysis.” |
| `CORTEX_EVAL__RESEARCH__CONTAMINATION_RULE` |  | What becomes of one if another falls into its time. “Retain the decision point, record every overlapping delivery, and exclude a contaminated proximal window from the primary analysis.” |

## Building it

These are not for Cortex itself, but for the scripts that build it. What a release needs is in
[Releases](release.md).

| Variable | What it is |
| --- | --- |
| `CORTEX_NATIVE_HOST_PYTHON` | Which Python runs the program that a browser starts, when Cortex runs from source. |
| `CORTEX_SIGN_IDENTITY` | The name of the certificate that signs the app. Without one it is signed ad hoc. |
| `CORTEX_NOTARIZE_PROFILE` | The profile of `notarytool` in the Keychain. With it the app is notarized. |
| `CORTEX_NOTARIZE_KEYCHAIN` | The Keychain it is in, if that is not the usual one. |
| `CORTEX_REQUIRE_NOTARIZATION` | The build fails if the app was not signed and notarized. |
| `CORTEX_ARTIFACT_ARCH` | For which processor the finished image has to be. |
| `CORTEX_RELEASE_EVIDENCE_DIR` | Where the checksums go, and what each check has said. |
| `CORTEX_RELEASE_TAG` | The tag that a release is made from. |
| `CORTEX_SKIP_EXT_BUILD` | With 1 the browser extension is taken as it was built before. |
| `CORTEX_SKIP_VSCODE_EXT_BUILD` | With 1 the extension for VS Code is, too. |
| `CORTEX_ROOT` | Where the source is, for PyInstaller. |

## Keys

A key for Claude belongs into the Keychain, and Settings, *Claude*, puts it there. For whoever develops,
one in the environment counts as well, if there is none in the Keychain. Never write one into a file that
Git sees.

| Variable | What it is |
| --- | --- |
| `ANTHROPIC_API_KEY` | A key from Anthropic. |
| `AWS_BEARER_TOKEN_BEDROCK` | A key for Amazon Bedrock. |
| `GOOGLE_APPLICATION_CREDENTIALS` | The file with a sign-in at Google, if it is not where `gcloud` puts it. |
