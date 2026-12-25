# Before you change something

How to set Cortex up, which commands there are and how a change gets in is in
[CONTRIBUTING.md](CONTRIBUTING.md). Where things are is in
[Architecture](docs/architecture.md). Here is what the design rests on and what has gone
wrong before, and with each rule the place that keeps it. Whoever has to break one changes
that place in the same commit, and says why.

Paths begin in `cortex/`. `browser_extension/` and `desktop_shell/` are in `cortex/apps/`.

## What the design rests on

| Rule | Kept by |
| --- | --- |
| Each piece of state has one owner. Everybody else asks it, and nobody writes past it. | [`services/parts.py`](cortex/services/parts.py), which joins them |
| `application`, then `libs`, `storage`, `link`, `services` and `apps`. Nothing imports what comes after it. And in `link` all but the outermost modules do without a clock, a socket and a disk, because the simulation runs them as they are. | `tests/unit/test_module_boundaries.py` |
| A document is composed once, with all its words, and drawn many times. Whoever draws it works out nothing about it. | [`contracts/views.json`](contracts/views.json) has one for every state, and the galleries of app, browser and editor draw exactly those |
| What a program has written is written again by it, never by hand. That goes for two pages as well: `docs/interfaces.md` takes its words from what is said about each message and route in the code, and `docs/settings.md` from what is said about each setting. Strangers read them. | [`scripts/generated.py`](cortex/scripts/generated.py), before each commit and in CI |
| Keep, then send, then tell. Nobody hears of anything that a crash could still undo. | [`link/outcome.py`](cortex/link/outcome.py), the simulation, and the kills in [countermand](packages/countermand/README.md)'s tests |
| One part that fails takes no other with it, and the person is told in one sentence. Whoever tells several, builds several or ends several calls each of them through `apart`. | `desktop_shell/mistakes.py`, `tests/unit/desktop/test_one_that_fails.py` |
| Two programs that have to do the same play the same recorded stories. | [`contracts/`](contracts), in Python and in TypeScript |
| No setting and no message that nobody uses. | `make contracts` |
| Cortex says what was to be seen and what somebody has said themselves, and never how they feel. | `tests/unit/test_presentation.py`, for every state of every page |
| A log says what kind of thing has happened, and never what a page, a file, a request or a key has said. | `tests/unit/claude/test_nothing_is_told.py` and others of that kind |

## Time

- **Three clocks, for three questions.** `unix_ms` is written down and shown, and can be set
  wrong. `monotonic_ns` says how long something takes within one process, and stands still
  while the lid is closed. `continuous_ns` goes on meanwhile, so it is the one for whatever
  another Mac or a person relies on; it counts from the start of the computer that
  `machine_boot` names. An end that a wrong clock must not put off is a `BoundedDeadline`.
  A pause must not end too early either, so only `continuous_ns` ends it, for as long as the Mac
  was not started again. ([`application/clock.py`](cortex/application/clock.py),
  `services/keeping/quiet.py`)
- **Time that nobody has seen does not count.** It counts if somebody looked at both ends of
  it and no more than 45 seconds lie between them. (`LONGEST_GAP` in
  `services/noticing/look.py`)
- **What cannot be told is not nothing.** It stays `None` up to the screen, where it is
  "Cortex can't tell." (`libs/ports/mac.py`, `services/estimate`)
- **"Not yet" is not "not there".** While something begins, it has a state and words of its
  own. Look at a build in its first five seconds, and not only afterwards.
  (`Running` in `desktop_shell/views/now.py`)

## Starting and stopping

- **For macOS, what a browser starts belongs to the browser**, which may not use the camera.
  `setsid`, `nohup` and `start_new_session` change nothing about that. So the app is opened
  by LaunchServices, and a checkout in the foreground of a Terminal.
  (`launch` in `scripts/native_host.py`)
- **The daemon is looked for by its number, its *listening* port and its command line, and
  then it has to be the program itself.** `lsof -ti tcp:9473` also names every browser and
  editor that is connected, and version 0.3.15 killed those. The words of its command line
  also stand in that of a shell which looks for them. (`libs/utils/daemon_process.py`,
  `tests/unit/test_daemon_process.py`)
- **The key is shown to nobody who has not proven that they know it.** A port belongs to the Mac
  and not to an account, so while Cortex does not run a program of another account can listen
  there. Over the WebSocket both sides prove it and neither says it, and Cortex goes first. Over
  HTTP Cortex proves it on the connection on which the key is shown after that. That somebody
  listens on its ports never means that Cortex runs. (`libs/auth/greeting.py`,
  `libs/auth/calling.py`, `apps/shared/src/wire/greeting.ts`, `tests/unit/test_the_greeting.py`)
- **It is ended in this order**: `SHUTDOWN` over the line, and 300 ms before that is left,
  because the message is lost otherwise; `POST /shutdown` with the key, if the line is still
  open; up to 20 seconds in which nobody disturbs it (the daemon takes 15 at most, the app 18);
  then the native host, which asks over HTTP as well, sends `SIGTERM`, and five seconds later
  `SIGKILL`. If there is no open line nobody has proven that they are Cortex, and the native
  host begins at once. It has stopped when somebody has seen that the process is gone, and not
  when it stops answering. (`browser_extension/worker/lifecycle`, `libs/utils/daemon_process.py`)
- **Of two on one Mac, the app ends only the one that is in its way**, and only once somebody has
  pressed that: it listens on the ports of this one, belongs to this account, and is Cortex by the
  word of macOS. Whoever is found by the name alone may be the app that asks. It gets `SIGTERM` and
  twenty seconds, because a version up to 0.6 shows its recap for twelve, and nothing begins before
  it is gone, though it has let its ports go. (`end_who_has` in `libs/utils/daemon_process.py`,
  `tests/whole/test_two_of_them.py`)
- **One thing at a time.** A start that is pressed during a stop waits for its end.
  (`browser_extension/worker/lifecycle`, `desktop_shell/app/engine.py`)
- **`QApplication.quit()` is a question.** `desktop_shell/app/life.py` takes it, puts everything
  away, and ends the event loop with `app.exit`. A test that replaces `quit()` proves
  nothing.
- **Try the end as hard as the beginning, and a second beginning after it**, also with the
  built app. A crash of 0.6.0 came there, and no test had seen it. `tests/whole` does that
  with the real program as a process of its own.
  (`tests/unit/desktop/test_the_engine.py`, `test_the_end.py`)
- **Nothing is loaded before the first picture that it does not need.** A page and a window
  are imported in the function that builds them. (`NOT_YET` in `tests/whole/test_the_program.py`)
- **What may hang gets a thread that ends with the process.** For any other thread Python
  waits at the end, for as long as it takes. (`application/threads.py`)
- **No thread that runs Python is of the class `background`.** On a busy Mac it gets no time
  for seconds, and if it holds Python's lock just then, everything else stands still too: up
  to 9.8 seconds were measured. (`application/urgency.py`)

## The camera

- **By its identifier, never by its place in a list**, which changes whenever a phone wakes up.
  A phone is never taken, and that is looked at once more when the camera is open.
  (`services/camera/cameras.py`)
- **The first two seconds of pictures are thrown away**, until the light is right.
  (`services/camera/use.py`)
- **It is released whatever happens**: an error, a lid, a stop while it is still opening.
  (`services/camera/session.py`)
- **What opens it by itself gives way to what somebody has just asked for.** A new use says in
  `_GIVES_WAY` to whom. (`services/camera/camera.py`)
- **Whoever has switched it off has closed it**, also one that is only about to open. So what was
  asked before an `await` is asked once more after it. (`services/watching/watching.py`)
- **Never `tccutil reset Camera` by itself.** That takes the camera away from every program on
  the Mac. For Cortex it is `tccutil reset Camera com.cortex.daemon`.
- **Each ad-hoc build is another program to macOS**, so it asks for the camera anew.

## Numbers

- **Whoever changes how a pulse or a breath is read measures it again** with
  `python -m cortex.scripts.qualify_camera`, and changes
  [the report](docs/research/camera-qualification.md) in the same commit. For the estimate
  that is [`research/focus-and-strain`](research/focus-and-strain/README.md) and the
  [model card](docs/model-cards/focus-and-strain.md).
- **What was learned of somebody proves itself before anybody hears of it**, against what knows
  nothing of the measurements. Whoever changes how that is done sees that each of the mistakes in
  `tests/unit/watching/test_learner.py` still turns it red.
- **Some data may not be passed on.** Neither the 4TU recordings nor anything made from them
  come into the repository, and no number in the program comes from SWELL-KW, Eyeblink8,
  UTA-RLDD, Toadstool or rPPG-10. These were only used to test.

## Browser and editor

- **A browser reads the manifest of the native host when it starts.** After it was installed or
  changed, quit the browser with Command-Q and open it again. Loading the extension anew is
  not enough.
- **Nobody else knows your `PATH`**, neither a browser nor an app that was opened from the
  Finder. The native host names its Python by its whole path, and the tools of an editor are
  taken out of its own bundle. (`scripts/install_native_host.py`,
  `desktop_shell/views/programs/this_mac.py`)
- **Nobody but our extension may ask the native host**, because it hands over the key. The
  id follows from the key in `manifest.json` and is the same everywhere.
  (`tests/unit/test_native_host_installer.py`)
- **A permission that is missing fails without a word.** What the extension uses stands in
  `manifest.json`, and once more in `browser_extension/tests/worker/manifest.spec.ts`.
- **Somebody's browser may be running what lies in `browser_extension/build/`.** `make ext`
  writes there, for whoever wants that. Tests build into `build/test`, with ports and a
  native host of their own.

## The app and its image

- **A browser is told `/Applications/Cortex.app` and no other place.** macOS runs a download
  that nobody has moved from an address of its own choosing, and tomorrow nothing is there.
  (`misplaced` in `desktop_shell/views/programs/this_mac.py`)
- **Ad hoc is signed without `--options runtime`**, because the hardened runtime then refuses
  Python's own library. With a Developer ID it has to be there.
  (`scripts/build_macos_app.sh`)
- **`LSBackgroundOnly` is `False`, written out.** Otherwise the last program in the bundle
  decides, which is the native host, and the app has no icon in the Dock and no keyboard.
  (`scripts/cortex.spec`, and the check of the finished image)
- **What Qt calls visible, nobody need have seen.** A window that opens behind a locked screen
  is exposed for Qt, and nothing says otherwise until it was in sight once. Whoever takes
  something for read asks `Seen`, which asks macOS. The page about what is new was over before
  its reader had come back. (`desktop_shell/views/seen.py`,
  `tests/unit/desktop/test_setup_from_before.py`)
- **No key in the app.** Anybody can unpack it. Keys are the person's own, in the Keychain.
- **No name, no machine and no home folder in a file that git tracks**, and nothing that a
  build or a test has made.

## Tests

- **`HOME` protects less than it seems.** `tests/conftest.py` gives every test a home, a
  screen and preferences of its own. Outside of pytest you have to: macOS keeps preferences
  and what opens at login by account, whatever `HOME` says, so whoever is about to touch them
  asks `is_own_home()` first. (`libs/utils/platform.py`)
- **With a home that was made up, start no installed browser and write nothing to the
  Keychain.** macOS puts "Keychain Not Found" in front of whoever sits there, with a button
  that takes all their passwords away. The tests start Playwright's Chromium
  (`browser_extension/tests/support/program.ts`), and `libs/utils/secrets.py` writes nothing
  where there is no Keychain.
- **No window, no sound and no camera for whoever sits there.** A script of your own sets
  `QT_QPA_PLATFORM=offscreen` itself.
- **Beside an installed Cortex, try yours on other ports**, `CORTEX_API__PORT` and
  `CORTEX_API__WS_PORT`, with a `HOME` and a `CORTEX_STORAGE__PATH` of its own.
- **No test ends a program that no test has started.** Cortex finds every Cortex on this Mac, and
  one of them may be yours. (`tests/support/only_ours.py`) So a mistake is put into the code that
  ends another one only together with that.
- **A test has the same hours wherever and whenever it runs**, those of UTC. One that begins at the
  real time, as every test with a relay does, begins at noon. A day begins at four in the morning, and
  at 03:36 the goal of a test on GitHub's Macs was one of yesterday before it was over.
  (`tests/support/hours.py`)
- **A test makes what it needs by itself.** Which one comes before it depends on how many processes
  there are. One that is alone says it at once: `pytest <file> -k <name>`.
- **A check that cannot fail is none.** Put the mistake in and see it turn red. For linked
  Macs and for undo, `tests/simulation` does that every time.
  `python -m cortex.tests.simulation.tell` lists the mistakes about linked Macs, and tells
  the story to which each of them leads.
- **A wait that is in vain once in a while is a fault, and no slow Mac**, until somebody has seen
  why. Five of them were found on one evening, and each had lost something of a person: a piece of
  their day, their quiet hours, the word about a link. The sixth came on a slow Mac of GitHub's
  alone: whoever hung up was ended while doing so, and a connection that nobody held any more went
  on answering for a Mac that had left. `until` in `tests/link/driver.py` says how
  every Mac stands then, and `pytest --busy 25` lets answers come late by chance, which shows such
  a fault within minutes. (`tests/support/busy.py`)
- **What is read before an `await` may not be written after it** without another look, unless a
  lock is held or one task alone writes it. (`_give_the_rest` in `services/sharing.py`)
- **If a step in CI fails, none after it has run.** Look which ones are missing. Once nothing
  was tested on Intel for six weeks, and nobody knew.
- **After the third attempt at one fault, stop.** Write down everything that could be the
  cause, and then look at each.

## Settings and Claude

- **If your change does nothing, look at the settings.** What was chosen in a window goes before
  the environment, that before `.env`, that before `libs/config/defaults.yaml`, and that
  before the code. (`tests/unit/test_where_settings_come_from.py`)
- **Sizes, colours and movements stand in `libs/design/design.yaml`**, for Qt and for the web.
- **Claude refuses what older models took.** `temperature`, `top_p` and `top_k` get a 400, and
  the newest models refuse a forced `tool_choice` as well. Cortex asks one model, with
  `output_config.format` and `effort: low`. 400, 401, 402, 403, 404, 413, 422 and a
  `stop_reason` of `refusal` or `max_tokens` end a request. 408, 409, 424, 429, 5xx, a broken
  connection and an answer that does not fit the form are tried once more, if three seconds
  and the money are left. `schema_enforcement_failed` says that it does not fit, and Bedrock
  says so with a 400.
  (`services/llm_engine`, `tests/unit/claude`)

## Commits

A branch is named after what it brings, and never has `codex` or `agent` in its name. A commit
keeps the name of the person who makes it, is signed off (`git commit -s`), and names no tool
as an author. Add only what belongs to the change: builds, reports of coverage, logs and
keys stay out.
