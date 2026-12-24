# Interfaces

For whoever writes a client: a program that draws what Cortex says, or lets it open something.
Everything here stays on one Mac. What several Macs tell each other is in
[Linked Macs](linked-macs.md).

## Two ports and one key

| Address | What it is for |
| --- | --- |
| `ws://127.0.0.1:9473` | everything that clients say and hear |
| `http://127.0.0.1:9472` | a few things that are asked for once, and take longer |

Nobody can reach them from another computer. On this Mac any program can, so both ask for the key: 64
hexadecimal digits in `~/Library/Application Support/Cortex/auth.token`, a file that only your
account can read. *Make a new one* in Settings, *Privacy*, puts another in its place. So read it
again each time you are turned away.

## The WebSocket

### The smallest client

It prints how the day stands, now and whenever that changes. It needs Python and
[`websockets`](https://websockets.readthedocs.io).

```python
import asyncio
import json
from pathlib import Path

import websockets

KEY = Path("~/Library/Application Support/Cortex/auth.token").expanduser()


async def main():
    async with websockets.connect("ws://127.0.0.1:9473") as cortex:

        async def say(what, **payload):
            await cortex.send(json.dumps({"type": what, "payload": payload}))

        await say("AUTH", auth_token=KEY.read_text().strip(), protocol_version="2.0")
        await say("IDENTIFY", client_type="desktop", client_instance_id="my-first-client")
        async for said in cortex:
            message = json.loads(said)
            if message["type"] == "DAY_VIEW":
                print(message["payload"]["title"], message["payload"]["detail"])


asyncio.run(main())
```

### The greeting

1. Say `AUTH` within 30 seconds, with the key and the versions you speak. `AUTH_OK` names the one that
   is spoken from here on. Today that is 2.0.
2. Say `IDENTIFY`: which kind of client you are, and a name of 8 to 128 letters that stays the same when
   you come back. If two come by one name, the later one stays.
3. Cortex says how things stand: `SETTINGS_SYNC`, `DAY_VIEW`, what is still to be undone in your program,
   and `SUGGESTION_VIEW` if there is one. A desktop also hears `CONNECTED` and `MACS_VIEW`.

There are four kinds of clients, because Cortex has to know what it may ask of one: `desktop`, `chrome`,
`edge` and `vscode`. The last three are asked what is open and are told to change something. Whoever only
wants to draw is a `desktop`.

### A message

It is one JSON object. `type` is one of the names below, and `payload` is what it says. A question has a
`correlation_id`, and its answer has the same one and always comes. If Cortex cannot answer, that is
`ERROR`. A client that has nothing to tell answers with an empty payload. An `event_id` names the message,
so that one that comes twice is heard once. The other fields say when it was sent and by which clock. They
are in [`ws_message.py`](../cortex/libs/schemas/ws_message.py), and may be left out.

What Cortex does not understand changes nothing. A connection ends for one of these reasons:

| Code | Why |
| --- | --- |
| 403, before it begins | A web page wants to connect. Only extensions may. |
| 1008 | No key was shown within 30 seconds. |
| 1011 | There was no key, a wrong one, or there is another by now. Or this client did not read for five seconds. |
| 1002 | There is no version that both speak. |
| 1000 | Cortex has ended, or the same client has come once more. |

Then come again, each time after a longer while. A message may have 4 MB. Of the documents only the latest
is sent to whoever is slow.

### Every message

<!-- messages: written by `python -m cortex.scripts.sync_interfaces`. Its words are those of the catalogue. -->
#### Coming and going

| Message | Way | What it says |
| --- | --- | --- |
| `AUTH` | client → Cortex | The first message of every client, with the key of this Mac and the versions of the protocol it speaks. Nothing else is heard before. |
| `AUTH_OK` | Cortex → client | The key was right. Names the version that is spoken from here on. |
| `PROTOCOL_ERROR` | Cortex → client | There is no version that both speak. The connection ends. |
| `IDENTIFY` | client → Cortex | Who this is: [`Identify`](../cortex/libs/schemas/ws_message.py). Cortex then says what concerns this client: its settings, the day, the suggestion, and every undo that waits for it. |
| `ERROR` | Cortex → client | The answer to a question that Cortex could not answer: `{code, detail}`. |
| `SHUTDOWN` | client → Cortex | Quit Cortex. The key has to be in it once more. |

#### What the surfaces draw

| Message | Way | What it says |
| --- | --- | --- |
| `DAY_VIEW` | Cortex → client | Today, ready to draw: [`DayView`](../cortex/libs/schemas/views.py). After IDENTIFY, when something in it changes, and once a minute while the person works. |
| `SUGGESTION_VIEW` | Cortex → client | The one suggestion there is, in its present phase: [`SuggestionView`](../cortex/libs/schemas/views.py). After IDENTIFY if there is one, and after every step of its life. |
| `REQUEST_DAYS` | desktop → Cortex | The desktop asks for past days: [`DaysRequest`](../cortex/libs/schemas/realtime.py). |
| `DAYS_VIEW` | Cortex → desktop | The answer: [`DaysView`](../cortex/libs/schemas/views.py). |
| `REQUEST_SESSIONS` | desktop → Cortex | The desktop asks what one day was made of: [`SessionsRequest`](../cortex/libs/schemas/realtime.py). |
| `SESSIONS` | Cortex → desktop | The answer: [`SessionsReply`](../cortex/libs/schemas/realtime.py). |
| `REQUEST_VIEW` | Cortex → desktop | A request to Claude that somebody wants to read before it goes, and how it stands: [`RequestView`](../cortex/libs/schemas/views.py). To the desktop alone, whoever has pressed "Ask Claude" and wherever. What somebody does with it there goes over HTTP. |
| `REQUEST_WENT` | desktop → Cortex | The desktop asks what went to Claude in the last seven days, and may want it forgotten first: [`WentRequest`](../cortex/libs/schemas/realtime.py). |
| `WENT_VIEW` | Cortex → desktop | The answer: [`WentView`](../cortex/libs/schemas/views.py). |
| `PAGE_WATCH` | client → Cortex | Somebody looks at a page now, or does not any more: [`PageWatch`](../cortex/libs/schemas/realtime.py). While the day is seen, or what went to Claude, Cortex looks more often whether others can see it too. The two pages below are only told while they are seen. |
| `FOCUS_VIEW` | Cortex → desktop | The page "Focus and strain": [`FocusView`](../cortex/libs/schemas/views.py). |
| `SPOKEN_VIEW` | Cortex → desktop | What the page "Interruptions" has besides the settings: [`SpokenView`](../cortex/libs/schemas/views.py). |
| `MACS_VIEW` | Cortex → desktop | The page "Your Macs": [`MacsView`](../cortex/libs/schemas/views.py). To the desktop alone, since the names of a person's Macs are nobody else's business. |

#### What somebody pressed

| Message | Way | What it says |
| --- | --- | --- |
| `SUGGESTION_ACT` | client → Cortex | A button on the suggestion: [`SuggestionAct`](../cortex/libs/schemas/views.py). `do` names exactly what was on the screen, and is the only thing in the product that lets anything be changed. `ask` has the desktop show what Claude would get, and sends nothing. |
| `PICK_UP_ACT` | client → Cortex | Rows to go on with: [`PickUpAct`](../cortex/libs/schemas/views.py). It is the permission to open exactly these. |
| `PAUSE_ACT` | client → Cortex | Quiet, or its end: [`PauseAct`](../cortex/libs/schemas/views.py). |
| `SAID_ACT` | desktop → Cortex | How a stretch of the day was, in the person's word: [`SaidAct`](../cortex/libs/schemas/views.py). From the desktop. |
| `FINDING_ACT` | desktop → Cortex | What is to follow from something the last weeks have in common: [`FindingAct`](../cortex/libs/schemas/views.py). From the desktop, and the settings come after it, because quiet hours are among them. |
| `SPEAK_ACT` | desktop → Cortex | Cortex may speak about something again: [`SpeakAct`](../cortex/libs/schemas/views.py). From the desktop. |
| `GOAL_SET` | client → Cortex | What the person works on: [`GoalSet`](../cortex/libs/schemas/ws_message.py). |
| `SETTINGS_SYNC` | desktop → Cortex; Cortex → client | To Cortex, from the desktop alone: [`SettingsAct`](../cortex/libs/schemas/settings.py). To every client, after IDENTIFY and after every change: [`SettingsSync`](../cortex/libs/schemas/ws_message.py), and to the desktop [`SettingsReport`](../cortex/libs/schemas/settings.py). |

#### Changes, and taking them back

| Message | Way | What it says |
| --- | --- | --- |
| `INTERVENTION_APPLY` | Cortex → browser, editor | Do this: [`InterventionApplyCommand`](../cortex/libs/schemas/intervention_transaction.py). To the one program that is to do it. |
| `INTERVENTION_RESTORE` | Cortex → browser, editor | Take this back: [`InterventionRestoreCommand`](../cortex/libs/schemas/intervention_transaction.py). To whoever has made it, and again until it is answered. |
| `INTERVENTION_RECEIPT` | browser, editor → Cortex | What came of it: [`InterventionReceiptBatch`](../cortex/libs/schemas/intervention_transaction.py). |
| `INTERVENTION_TRANSACTION_STATE` | Cortex → browser, editor | The reports have been written down: [`TransactionState`](../cortex/libs/schemas/ws_message.py). In the state `kept` a change stays for good, and whoever made it can forget how to take it back. |
| `INTERVENTION_RECEIPT_REJECTED` | Cortex → browser, editor | The reports have not been taken: [`ReceiptRejected`](../cortex/libs/schemas/ws_message.py). |

#### Questions

| Message | Way | What it says |
| --- | --- | --- |
| `CONTEXT_REQUEST` | Cortex → browser, editor | What do you have in front of you? To an editor window or a browser, while the person works and wants suggestions. |
| `CONTEXT_RESPONSE` | browser, editor → Cortex | The answer: `{browser_context}`, or `{editor_context, used_at_unix_ms}`. |
| `WORKSPACE_REPORT` | Cortex → browser, editor, and back | What is open that could be gone on with elsewhere? The answer has the same name: [`WorkspaceReport`](../cortex/libs/schemas/views.py). |
| `FORGET_EVERYTHING` | Cortex → browser, editor, and back | The person wants everything erased. A browser and an editor erase what they keep of it, and then answer by the same name: [`Forgotten`](../cortex/libs/schemas/ws_message.py). |
| `FORGET_FOCUS` | desktop → Cortex, and back | The desktop wants everything forgotten that is known of focus and strain on this Mac: what was estimated, found and said, and what Cortex is silent about. The days stay. The answer comes by the same name: [`Forgotten`](../cortex/libs/schemas/ws_message.py). |
| `BREATHING_SCREEN` | Cortex → desktop, and back | Open the breathing screen: [`BreathingScreen`](../cortex/libs/schemas/realtime.py), to the desktop. Its answer comes by the same name when the screen is closed: [`BreathingDone`](../cortex/libs/schemas/realtime.py). |

#### What a browser or an editor tells by itself

| Message | Way | What it says |
| --- | --- | --- |
| `ACTIVITY_SYNC` | browser → Cortex | How far somebody is on the pages of the learning sites: `{activities: [ActivitySummary]}`. |
| `LEETCODE_CONTEXT_UPDATE` | browser → Cortex | How somebody gets on with a problem: [`LeetCodeContext`](../cortex/libs/schemas/leetcode.py). |
| `IN_FRONT` | browser, editor → Cortex | Another place is in front in this program now: [`InFront`](../cortex/libs/schemas/context.py). From a browser the tab, from an editor the file, and from both an empty one when their window is behind another one. It is sent when that happens and never by the clock, at most once a second, and not from a private window. Whoever says this is not asked for it again and again. |
| `STEP` | editor → Cortex | A step of the work is over in the editor that has the keyboard: [`StepOver`](../cortex/libs/schemas/context.py). |

#### For the desktop

| Message | Way | What it says |
| --- | --- | --- |
| `RAISE_DASHBOARD` | Cortex → desktop | Come to the front: `{target}` may name a page. |
| `CONNECTED` | Cortex → desktop | Which programs are connected: [`Connected`](../cortex/libs/schemas/realtime.py). After IDENTIFY, and whenever one comes or goes. |
| `MAC_NEWS` | desktop → Cortex, and back | What macOS tells only an app: [`MacNews`](../cortex/libs/schemas/realtime.py). The desktop says that this Mac is about to fall asleep, and waits for the answer by the same name before it lets it. |
| `CAMERA_ACT` | desktop → Cortex | Somebody wants something of the camera, or has had enough of it: [`CameraAct`](../cortex/libs/schemas/realtime.py). |
| `LOOK_VIEW` | Cortex → desktop | How it stands with a look that was asked for: [`LookView`](../cortex/libs/schemas/realtime.py). When the camera has opened, and when it is over. |
| `BREATH` | Cortex → desktop | Somebody's own breath, five times a second: [`Breath`](../cortex/libs/schemas/realtime.py). The last one says that it is over. |
| `STATE_WATCH` | desktop → Cortex | Somebody looks at Diagnostics now, or does not any more: [`StateWatch`](../cortex/libs/schemas/realtime.py). |
| `STATE_UPDATE` | Cortex → desktop | How Cortex is doing, only to windows that have asked for it: [`StateUpdatePayload`](../cortex/libs/schemas/realtime.py). |
| `COST_REQUEST` | desktop → Cortex | What has Claude cost? |
| `COST_RESPONSE` | Cortex → desktop | The answer: [`CostResponse`](../cortex/libs/schemas/realtime.py). |
| `TEST_PROVIDER` | desktop → Cortex | Could Claude be asked now? [`TestProviderRequest`](../cortex/libs/schemas/realtime.py). Nothing is sent to find out. |
| `TEST_PROVIDER_RESULT` | Cortex → desktop | The answer: [`TestProviderResult`](../cortex/libs/schemas/realtime.py). |
<!-- end of messages -->

## What a surface draws

Cortex composes each document once, words included, and everybody draws the same. The forms are in
[`views.py`](../cortex/libs/schemas/views.py), and [`contracts/views.json`](../contracts/views.json) has an
example of every state there is.

| Document | What it shows | What comes back |
| --- | --- | --- |
| `DayView` | the goal, the line of the day, what can be picked up, a pause | `GOAL_SET`, `PAUSE_ACT`, `PICK_UP_ACT` |
| `SuggestionView` | the one suggestion, from the offer to the undo | `SUGGESTION_ACT` |
| `DaysView`, `SessionsReply` | earlier days, and what one was made of | `SAID_ACT`, `FINDING_ACT` |
| `FocusView`, `SpokenView` | two pages of Settings | `SAID_ACT`, `FINDING_ACT`, `SPEAK_ACT` |
| `MacsView` | the page *Your Macs* | the routes below `/link` |
| `RequestView` | one request to Claude, word for word, and what came of it. For the desktop alone | the routes below `/privacy/context`, and `SETTINGS_SYNC` for *Go ahead* |
| `WentView` | what went to Claude in the last seven days. For the desktop alone | `REQUEST_WENT` |

- Draw the words as they are, and make up none. What is not in the document Cortex does not know, or does
  not want on a screen that others can see.
- `rev` only grows. A document with a smaller one than you have is an old one that comes late.
- A press names what was on the screen: the `id`, and for `do` also `manifest_sha256` and `step_ids`, as they
  stood there. If the suggestion is another one by now, nothing happens.
- After every press there is a new document, also if nothing is different. Let the button wait for it.

## What it takes to change something

A browser and an editor carry out what somebody has agreed to. That is more than a client that draws: the
command may come twice, the undo may come first, and the program may end in the middle. So do not write
this part yourself. [`countermand`](../packages/countermand/README.md) does all of it, in Python and in TypeScript,
and wants to know four things of you: how a change is made, how it is found again, whether somebody has made
it their own, and how it is taken back.

There are five steps that Cortex can ask for. The browser opens a page (`open_url`), opens a search
(`search_error`) and brings a tab forward (`highlight_tab`). The editor shows a line of a file
(`resume_last_active_file`, `open_workspace_file`). Refuse anything else, whoever asks.

[`contracts/participant`](../contracts/participant/README.md) has stories told in real messages. Your client is
done when it ends each of them the way it is written there.

## HTTP

Show the key in a header, as `X-Cortex-Auth-Token: <key>` or `Authorization: Bearer <key>`. Only `/health`
answers without it, and tells whether Cortex runs, its version and since when.

<!-- routes: written by `python -m cortex.scripts.sync_interfaces`. Its words are those of the routes. -->
| Route | What it does |
| --- | --- |
| `GET /health` | Whether Cortex is there, and works. |
| `POST /shutdown` | Quit. The answer goes out first. |
| `POST /dashboard/raise` | Bring the window of the desktop app to the front, if there is one. It wants [`DashboardRaiseRequest`](../cortex/libs/schemas/api.py). |
| `POST /key/another` | Make another key. Whoever is connected has shown the old one, and has to come back. |
| `GET /storage/status` | How the database is doing, looked at just now, and how long what is in it is kept. |
| `POST /storage/copy` | Make a copy of everything, for whoever asks to move it to where the person wants it. |
| `POST /storage/delete` | Erase what was asked for, and say what may be left outside. It wants [`StorageDeleteRequest`](../cortex/libs/schemas/storage.py). |
| `POST /privacy/context/preview/current` | Prepare a request from what is in front of somebody now, and from what was noticed. It wants [`CurrentContextPreviewRequest`](../cortex/libs/schemas/privacy.py). |
| `POST /privacy/context/confirm` | Send exactly what was shown, once. The answer is what came of it. It wants [`ContextPreviewConfirmationRequest`](../cortex/libs/schemas/privacy.py). |
| `DELETE /privacy/context/preview/{name}` | What was shown is not to be sent, or somebody has seen what came of it. It is forgotten. |
| `POST /link/…` | One route for each thing that can be pressed on the page "Your Macs". The answer only says that it was done or has begun: how it looks then comes as `MACS_VIEW`, to every window. What came to nothing is answered with `409` and a sentence for the person. They end in `code`, `code/hide`, `answer`, `join`, `join/stop`, `name`, `unlink`, `leave`, `share`, `apart`, `door`, `retry`, and what they want is in [`link.py`](../cortex/libs/schemas/link.py). |
| `POST /policy/diagnostics` | Write down what was decided on one day and what followed. It says nothing about causes. It wants [`PolicyDiagnosticsRequest`](../cortex/libs/schemas/policy.py). |
| `POST /research/mrt/export` | Write the draws of the study that runs now into a file. What it is to show was written down before it began, and only that study is exported. It wants [`MRTExportRequest`](../cortex/libs/schemas/policy.py). |
| `POST /research/mrt/analyze` | Work out what an exported file shows, and how sure that is, and write a report. It wants [`MRTAnalysisRequest`](../cortex/libs/schemas/policy.py). |
<!-- end of routes -->

| Answer | What it means |
| --- | --- |
| 401 | no key, or a wrong one |
| 409 | It came to nothing. `detail` says why, below `/link` in a sentence for the person. |
| 413 | more than 2 MB |
| 422 | The request has another form. The answer says where, and never repeats what was sent. |
| 429 | too often. `retry_after_seconds` says how long to wait. |
| 503 | It could not be written down, or whoever was asked for it did not answer. |

## Native messaging

An extension can neither start a program nor read a file. So Chrome and Edge start `CortexNativeHost` for a
single question. Its name for them is `com.cortex.launcher`. A question and its answer are four bytes with
the length, least first, and then JSON. The forms are in
[`native_messaging.py`](../cortex/libs/schemas/native_messaging.py).

| `command` | What it does |
| --- | --- |
| `launch` | starts Cortex, unless it runs, and answers once clients can connect |
| `stop` | ends Cortex |
| `status` | says whether it runs |
| `get_auth_token` | hands over the key |
| `raise_dashboard` | brings the window forward, on the page that `target` names |

The browser lets no other extension near it: the file that leads to the program names the identity of ours.

## Adding a message

1. Give it a name in [`ws_message_types.py`](../cortex/libs/schemas/ws_message_types.py), in the group where it
   belongs, with a sentence that says what it is and when it comes. What is in it is a model beside the
   others.
2. If clients say it, add a row to the table in [`reception.py`](../cortex/services/reception.py): what has to
   be in it, who may say it, and who takes it. Nothing else reaches Cortex.
3. Say who hears it: in `browser_extension/worker/routes/frames.ts`, which does not compile until the
   message is in one of its two lists, in `vscode_extension/src/extension.ts`, or in
   `desktop_shell/app/presenter.py`.
4. Run `make generate`. It writes the types for the extensions and the table on this page, and says so if
   nobody says the message, or nobody hears it.
