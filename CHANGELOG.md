# Changelog

All notable changes to Cortex. The format follows
[Keep a Changelog](https://keepachangelog.com/) and the project adheres
to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [v0.8.0] — not released yet

### New

- **The camera can stay open while you work**, if you switch that on. It has a page of its own now,
  *Camera*, in Settings, with everything that opens it. Cortex then knows reading from an empty
  chair within a minute and a half, and notices when you are with your phone and not with your
  screen. Where your screens are it learns from which way you look while you type. The page draws
  the face that it sees with a few lines, says your pulse and your breathing of this moment, and
  draws both over the day, with how long your eyes were closed, around what is usual for you.
  No picture is kept, and nothing of it leaves your Mac.
- **It asks how it was**, if you want that: *Easy*, *As usual* or *Hard going*, at most five times a day,
  when your hands rest. From twenty answers on it guesses what you would say, and keeps count of how
  often it is right. It speaks of a hard half hour only once it is better than a simple rule, and all
  that follows is that a break comes sooner. For most people it will stay silent, and
  *Focus and strain* says how it stands.

### Different

- *Look for a minute* and *Check that you’re there* have moved to *Camera*.
- *It is hard going* is a question with three answers.
- *Erase what it knows* also erases what the camera has read.

## [v0.7.1] — 2026-12-25

Cortex was a dashboard for estimates from the camera. It is a line through your day
now, four reasons to speak, and an undo you can rely on, on every Mac you work on.
Most of the program is new, and more of the old one is gone than was added.

There is a tag for 0.7.0 and no release: its image for Intel would have needed a library
that only a Mac with Homebrew has, so it was never finished. Since then two things are
different. That library is built for Intel from its source now. And the oldest macOS is 14
and no longer 13, because numpy, which works out what the camera sees, is not made for that.

### If you come from an earlier version

- Your days, sessions, goals, settings and your key are taken over at the first start.
  A copy of the database as it was stays beside it, in `migration-backups`. If you have
  both the app and a checkout, open the app first: the first one that starts takes them.
- If the old Cortex is still open, the new one says so, and one press has it quit.
- The first start opens a short page about what is new and what has gone. One thing on it
  is switched on from the beginning, the estimate of how long you stay with one thing, and
  can be switched off right there.
- Cortex needs neither Accessibility nor Input Monitoring any more. You can take both
  away from it in System Settings, under Privacy & Security.
- App and extensions go together. A browser that was connected still is: quit it once with
  Command-Q and open it again. An editor needs the new extension: *Update*, in Settings,
  *Browser and editor*, puts it in.
- Clients that you wrote yourself need the new greeting, and find the key in another file.
  [Interfaces](docs/interfaces.md) has the smallest one that works.
- If you used Claude through Amazon Bedrock, that goes on. The first way for everybody
  else is a key from Anthropic.

### New

- **The day is one line.** One ruled line for each Mac, one stroke for wherever you are.
  It is heavier where you stayed with one thing, and what was hard going is underlined
  with the reason. If that is wrong, press the line and say so. A pause is two bars with
  its time beside them. Whoever watches a lecture is there, also without a touch. *Days*
  has all of them on one scale, for 180 days, and a day that you do not want kept can be
  erased by itself.
- **A first run that teaches the line.** Five stops under one example day, and each adds
  one sign to it.
- **Linked Macs.** Goals, days and the place you were at come along to your other Macs,
  and a pause holds on all of them. A small relay that you run yourself settles the
  order and can read nothing. [How they agree](docs/linked-macs.md), what was assumed,
  and what nobody has tried.
- **Four reasons to speak.** The same error in sight for eight minutes of work, a third
  failed attempt at one problem, ten minutes elsewhere although you had named a goal,
  eight pages in four minutes. Each comes with one step, and is said when you save, when
  a run ends or when your hands rest. At most two an hour, unless you choose otherwise.
- **A break, now and then.** Once a day after long work, later if you are deep in
  something, sooner if you have said that it is hard going. Whoever passes it over three
  times in a row is left alone for some days. You can also have one every so many
  minutes, or none.
- **An undo that holds.** For five minutes, one press takes back what Cortex has done,
  also after a crash, a restart or while the browser is closed. What you have used since
  stays yours. The rules are a library of their own, for Python and TypeScript:
  [countermand](packages/countermand/README.md).
- **Focus and strain, said honestly.** How long you stayed with one thing is worked out
  from which program, page or file was in front. Strain cannot be read from hands, pulse
  or face, so there is no number for it: there are facts, and your own word.
  [What was measured](docs/model-cards/focus-and-strain.md).
- **Five minutes of breathing**, with your own breath beside the line if you let the
  camera look. The camera is closed at all other times, but for a look you ask for and,
  if you switch that on, a second to see whether you are still there.
  [What it can read](docs/research/camera-qualification.md).
- **Claude, if you like.** It is asked about an error that stays, or a hard problem, and
  about nothing else. You read each request before it goes, or agree to an example once
  and read afterwards what went. Code goes along only if you want that. There is a limit
  in dollars, and every error says whether anything had left your Mac.
- **New windows, new pages in the browser, a new panel in VS Code**, all drawn from the
  same documents and with the same kit. The new tab shows your day. *Stay on this* lets
  eleven sites wait and any that you name, for minutes or until you let go.
- **Opening at login**, if you switch it on. Then only the mark in the menu bar comes.
- An iPhone is never taken for the camera of your Mac.
- **Nobody is shown the key of your Mac who has not proven that they know it.** Another
  account on the same Mac could listen on Cortex's ports while it did not run, and the
  browser and the editor gave it the key. Now both sides prove it and neither says it.
  [How](SECURITY.md).

### Changed

- The app and the program behind it are one process. There is one way to start it and one
  to end it: *Quit* puts everything away first, also when you log out or shut down.
- The browser extension needs five permissions and is 241 KB. It draws nothing into the
  pages you visit any more.
- The app is 113 MB and was 558. While you type, with a browser and an editor
  connected, it takes about 0.1 % of one core and wakes the processor once a second, and
  about half of that while nobody is there. That was measured on a MacBook with an M4 in
  Low Power Mode, where every program takes a larger share than at the plug.
- "Erase everything" also reaches the browser and the editor, those as well that are
  closed at that moment, as soon as they are back. What is deleted or over its time is
  gone from the file to the last byte.
- The copy of everything that Cortex keeps is one file with all of it.
- Cortex listens at 127.0.0.1 and nowhere else. A line `CORTEX_API__HOST` in a `.env` is
  passed over.
- The app has the licences of all that is in it: *Licences*, at the foot of *Diagnostics*.

### Gone

- States, scores, body load, gauges, the seven-day average, the Week and Month pages.
- Pulse variability, blinks, posture, calibration and personal baselines.
- Focus protection with its two lists. *Stay on this* takes its place. Sites that you had
  named yourself you name once more, in the browser; the first start reads them out.
- The slider for sensitivity, the colour palettes, choosing kinds of steps one by one,
  and breathing patterns to choose from.
- Notifications of macOS, the panel and the hints inside web pages, the shortcuts ⌘⇧/,
  ⌘⇧D and ⌘⇧R.
- The launcher on port 9471, `/metrics`, and exports of single kinds of data.

### About earlier versions

- MediaPipe, which Cortex contained up to 0.6, reports to Google that it is used, and how.
  No pictures go along. We learned of it while taking it out.
- The build wrote a file with settings into the app that went before the defaults for
  everybody. It held no secret.
- The run that was to release 0.6.0 stopped at Apple's HTTP 403, because an agreement was
  missing or had expired. So there is no download of it. [The guide to
  releases](docs/release.md#when-it-stops) says what clears that.
- The commits of 0.6.0 had gone out under a second account's email. Author, committer and
  sign-off were put right, with content, names, dates and messages unchanged, and `v0.6.0`
  was created again on the corrected history.

### For developers

- `cortex/link` holds the protocol between Macs as a pure core, played in a simulator
  through random hours with forty-five mistakes planted one at a time. `specs/` has two
  models in TLA+, and recorded runs of the code are checked against one of them.
- `contracts/` has every state that every surface must draw, the stories every
  participant must end alike, and recorded sessions that both relays must repeat.
- `make together` takes the app, a real Chromium and the extension of the editor through
  whole days, and reads every surface after every step. `cortex/tests/process` kills real
  processes at moments that chance chooses.
- `make test` runs on all cores.
- `python -m cortex.scripts.generated` makes everything that a program writes.
- 126 Python packages are locked where there were 185. MediaPipe, OpenCV, SciPy, ONNX
  Runtime, Redis, Prometheus and pynput are out, Plasmo and React as well.

## [v0.6.0] — 2026-11-26

Camera physiology becomes optional corroborating evidence for the support
rules: `deterministic-support` 3.0.0, feature schema `support-features-v3.0.0`,
[ADR 0008](docs/adr/0008-qualified-camera-physiology.md). Until 0.5.1 every
camera value was diagnostic-only. The release also carries a backend and a
client audit round, each fix with a regression test.

### Camera physiology — evidence limits

- Heart rate and SDNN were checked against ECG on 21 public recordings
  (4TU.ResearchData, Hoffman & Lakens 2020): heart rate MAE 1.8 BPM on the
  33 % of windows it published, SDNN MAE 8.2 ms on 21 %. Every published value
  came from **one participant**.
- For the two participants with intermediate and dark skin tone the estimator
  published nothing. For such users the rules stay behavior-only. For one of
  them, in bright light, the strongest spectral peak matched the ECG in more
  than four windows of five and the gate still rejected it.
- The publication gate and the acceptance criteria were set with the same
  recordings in view; there is no held-out data. Breathing rate has only
  simulated truth behind it, and blink rate and eye closure were not checked
  against anything. "Qualified" applies to heart rate and SDNN only.
- RMSSD (MAE 22.8 ms, 9 % within 15 ms) and the other beat-to-beat measures
  did not qualify and are not inputs.
- Agreement with a reference sensor does not show a need for support. Cortex
  is not a medical device; its outputs are not diagnoses or measurements of
  stress.

### Camera physiology — measurement

- Rebuild the pulse estimator (`pulse-v2/3.0.0`, `hrv-v2/3.2.0`) around the
  whole facial skin (face outline minus eyes, brows and lips), a 20 s POS
  window (10 s while it fills) and narrow-band Hilbert-phase beat timing on
  which overlapping windows vote.
- Publish a rate only when the harmonic signal-to-noise ratio reaches 3 dB; a
  weaker window may only continue a rate a 3 dB window established within the
  last 60 s. The in-band ratio it replaces had the same median for right and
  wrong rates. The second harmonic counts only up to half the fundamental:
  uncapped, a weak line at half the true rate was confirmed by the real pulse
  and published 51 BPM for a 101 BPM heart.
- Window quality is cardiac-line strength times acquisition quality.
  Multiplying in per-frame scores that rarely exceed 0.6 rejected about half
  of otherwise-ready windows.
- Compute SDNN over the trailing three minutes, from at least 80 accepted
  intervals. The window ends at the current pulse window, and no variability
  value is published once the newest accepted beat is more than 10 s old:
  the last SDNN had been re-published unchanged after the person left the
  camera. Breathing rate comes from
  three channels (pulse-amplitude envelope, vertical head movement,
  beat-interval modulation) and is published only when head movement and a
  pulse-derived channel agree: the two pulse-derived channels alone agreed on
  a rate 5 /min too low on simulated recordings. The envelope channel abstains
  without a cardiac line. A requirement of the full
  45.0 s, which a 30 fps buffer (44.97 s) never met, had prevented any
  breathing rate from being published; it is now a share of the window.
- Face-skin extraction returns no region for a partial landmark set instead of
  raising `IndexError`.
- Add `python -m cortex.scripts.qualify_physiology`, which replays simulated
  truth and the ECG-referenced videos through the production capture and
  physiology path against per-metric acceptance criteria. No pulse, SDNN or
  breathing rate was published on the eighteen signal-free simulated
  recordings. `make qualify-physiology` runs the simulated half with
  `--check`, which fails when heart rate, SDNN or breathing rate misses its
  criterion or anything is published without a pulse; `make verify` includes
  it.
- `signal.rppg.experimental_hrv_enabled` and
  `signal.rppg.experimental_respiration_enabled` now default to true.

### Camera physiology — inference and suggestions

- Heart rate, SDNN, breathing rate, blink rate and eye-closure share are
  production features. The first four are read against a personal reference
  learned over two minutes and sixty valid values, adapting with a one-hour
  half-life; calibration seeds the blink reference only, for the camera it
  was taken with. Eye-closure share is read as an absolute fraction. A
  different physical camera discards the reference.
- Blink rate and eye-closure share, which no reference sensor checked, are
  read only while heart rate or SDNN is usable in the same evaluation. With
  no pulse the physiology block is empty.
- Mix the physiology block into a state only where that state's own behavior
  rule is eligible, with weight `state.physiology_weight` (default 0.35,
  capped below the smoother's entry threshold). Physiology may lower any
  eligible score and may raise one only when the behavior score alone already
  reaches the entry threshold, so a weak or ambiguous behavioral reading
  cannot become an estimate because of the camera. Camera evidence alone
  cannot make any hypothesis the estimate. With no camera, no face, no pulse,
  no reference or `state.physiology_weight: 0` every score equals the
  behavior-only 2.6.0 score; behavior weights, transforms, gates and temporal
  behavior are unchanged.
- Model identity grows from eleven to twenty-one components (physiology
  evidence, personal reference and camera estimators).
- A strain load integrates the support-likely physiology block and drains
  during calm. Crossing its threshold (600 strain-seconds by default) suggests
  one three-minute paced-breathing break through the shared interruption gate;
  a refused crossing stays owed and is retried at most every 30 s, and a
  completed break pays the load back. The suggestion needs a camera reading
  from the last 30 s, goes to the desktop app and the client in front, and
  says that camera readings have stayed away from the person's usual level
  without naming stress.
  `intervention.enable_strain_break_suggestions` (on by default) turns it off.
  The load is a pacing aid, not a measure of stress.
- Everything that used to be handed RMSSD now receives SDNN or nothing.
  Session reports and multi-day trends record mean SDNN (`avg_hrv_sdnn`);
  `avg_hrv_rmssd` still decodes in older files but is no longer written or
  read into the trend. The
  coding-practice struggle detector stays behavior-led and needs a rising
  strain load, or SDNN below 80 % of the personal reference, to corroborate
  it. The two coach modes that physiology alone would establish stay
  contained, and the coach's mode resolver is given no strain load.

### Camera physiology — interface

- The desktop dashboard and the browser popup show Pulse, HRV (SDNN),
  breathing rate and blink rate, and "Body load N% of your break level" once
  physiology has been read against a reference. The values clear with the face
  or capture. History shows a session's peak load against the default break
  level, only when camera physiology produced one.
- A strain-load suggestion appears as the dashboard pill "Take a breather?",
  the browser toast "Breathing break?" and an editor notification. The pill
  is shown only during a live session and is cleared when the session ends.
  `BREAK_RECOMMENDATION` carries `basis: physiological_strain`; a message with
  the legacy stress-integral basis is still ignored, and
  `GET /api/stress-integral` still reports unavailable.
- `STATE_UPDATE` biometrics add `hrv_sdnn`, `pulse_quality`, `strain`,
  `strain_load_ratio` and `physiology_reference_ready`; `respiration_rate` and
  `stress_integral` (the strain load in strain-seconds) are populated.
  `hrv_rmssd` is always null. TypeScript schemas are regenerated.

### Backend audit fixes

- Consent: register the LeetCode coach cues in the consent policy, so the
  pattern-ladder hint is no longer denied on every call; start each earned tier
  with a clean rejection count; never de-escalate an action below its own
  policy minimum.
- Proposals: release the intervention slot when a proposal closes unapplied
  (in `suggest_only`, every proposal after the first had been refused for the
  rest of the session); stop dropping ratings and dismissals without a
  correlation id as stale acknowledgements; drop the close action of a tab the
  safety rules keep; keep editor-error guidance in the rule-based plan when
  browser tabs are open; answer **Why?** with the trigger-time rationale even
  when it was empty.
- Context: stop classifying Xcode as VS Code; classify only `x.com` itself as
  social (dropbox.com and fedex.com had been); feed the telemetry
  window-switch rate into workspace complexity; collect browser context and
  send LeetCode cues to Edge as well as Chrome.
- Time and quiet state: do not credit a machine sleep to the session's last
  state; re-arm the focus-break reminder after an observed break; persist
  **Pause all sensing** when it is set and when it is lifted; keep an explicit
  pause and report the real quiet state when settings are applied; make the
  microphone receptivity probe answer on macOS, so the active-call receptivity
  block and the guided break's audio mute can engage.
- Settings and spend: apply the Settings daily LLM cap to the spend
  kill-switch; move the trigger threshold around its default for the
  sensitivity slider instead of raising it on every Apply.
- Routes and integration: `/api/launch` reports an unknown project as not
  launched; pass `launcher.user_command_allowlist` to the project launcher;
  `/api/feedback` answers 503 when a bug report failed to save; wire the
  macOS banner **Open** and **Snooze** buttons to the daemon and re-arm them
  after an in-process restart. Make the cost-ledger midnight test independent
  of the season.

### Client audit fixes

- Desktop correlation and quiet state: WebSocket-mode dismissals carry the
  trigger correlation id, overlay ratings and tray **Pause** reach the daemon,
  and the pause flag and tray item follow quiet changes made elsewhere; a
  paused tray shows Paused rather than a reading frozen at the pause, and
  pausing keeps the menu-bar tooltip's withheld status. Only a user's
  dismissal of the suggestion card counts as a rejection. The desktop
  WebSocket bridge and the privacy controller's loopback requests bypass any
  configured proxy, and the auth-first bridge test fake accepts the proxy
  keyword.
- Desktop accessibility: Tab order follows the suggestion card, Settings and
  the setup wizard; tabbing through the recap sheet holds it open; VoiceOver
  names the Settings controls and context-review text areas and reads the
  status pill, health banner, spend chip, Pause capsule and "This session"
  numbers.
- Desktop History: times use the user's clock; the hourly heatmap keeps the
  local hour across a DST change; empty states and "No interventions" respect
  the report's intervention count, and the empty Interventions copy no longer
  prints the engine state; a failed or late session detail no longer shows or
  reopens a report.
- Desktop Settings, onboarding and dashboard: closing Settings without Apply
  discards unapplied edits and restores every control; a sync saves only its
  keys; a daemon-synced quiet state becomes the Apply baseline; "Test
  connection" stops saying Testing... when nothing answers; a Keychain token
  completes the Claude step; the calibration card reports a saved profile as
  saved; a successful external request no longer shows the last failure's
  heading; Connections re-probe updates the card's verdict; elided labels keep
  their text on resize; "This session" numbers restart with a new session; the
  breathing circle stays empty through the post-exhale hold.
- Browser extension: ratings and notification opens carry the trigger
  correlation id; a timed quiet mode ends at its end time; the popup's daily
  totals follow the local day; a popup opened after the trigger shows the full
  intervention card.
- VS Code: echo the trigger correlation id so dismissals and ratings land;
  expire the estimate ten seconds after the last update; clear the panel on
  `DISMISS_OVERLAY`; let a lapsed quiet mode stop masking the status bar;
  ignore frames from a released socket; stop saying "connecting" when
  connected; announce the selected rating; open the view when asked before it
  was ever shown; wire the desktop-not-focused pulse and Snooze toast.

### Audit follow-ups

- Browser focus sessions match `x.com` as a host. The unanchored pattern also
  matched dropbox.com, fedex.com, box.com and linux.com, which every preset
  therefore treated as distractions.
- The native host, the launcher agent and the launcher installer reach the
  daemon on loopback without a proxy. With an HTTP proxy configured their
  health checks read as "not running" and `/shutdown` never arrived.
- The desktop shell acts on `RAISE_DASHBOARD` in both of its modes. A tap on a
  macOS banner, or the browser's request to open Cortex, was broadcast to the
  desktop and dropped.

### Found by running the installed build

- Ending a session and starting another no longer crashes the app. pynput's
  keyboard listener thread read the keyboard layout through HIToolbox, which
  traps off the main thread on current macOS (`SIGTRAP` in
  `dispatch_assert_queue`). The listening path never uses that layout, so the
  listener skips the read.
- The camera permission prompt says what the camera is used for and that
  frames are analysed in memory and not saved or sent.
- Camera-offline guidance on the dashboard, in Settings and in the browser
  popup points at Cortex's own Settings, which asks macOS for first-use access.
  An app that was never asked has no row under System Settings → Camera.
- Pause is disabled once a session has ended.
- A camera that is still starting is no longer reported as offline. Opening
  the camera and loading the face model takes about twelve seconds, and
  through that window the dashboard and the browser popup said "Camera
  offline — open Settings to allow camera access" at every launch, to a user
  who had already granted the permission. `STATE_UPDATE` carries
  `capture.starting` for that window and both clients say "Starting camera…";
  the offline guidance is kept for a capture that failed or went away. The
  same holds for the restart after the permission is granted, after a
  calibration and after a pause: a start in flight is reported in preference
  to the failure it is retrying, and the mark is held until the first frame
  arrives (for at most five seconds), so no update in between reads as
  offline.

### Found by an independent review

One review round read the change cold. Each defect below was found by it or
while fixing its findings, and is fixed with a regression test; the sections
above describe the corrected behavior. They are listed here because every one
of them contradicted a statement the release made about itself.

- Camera evidence could lift a behavior score below the entry threshold past
  it, so a weak or ambiguous behavioral reading became the estimate.
- Blink rate and eye-closure share moved scores when the camera yielded no
  pulse at all.
- The last SDNN was re-published unchanged after the pulse was lost, for as
  long as beats stayed in the buffer.
- A strain-load break could be offered after the person had left the camera,
  went to every connected client, and was worded as a statement about strain.
- The dashboard's break pill could appear outside a live session and outlive
  the session it belonged to.
- Calibration levels measured through one camera could seed the personal
  reference for another.
- A window whose only variability value was RMSSD produced an invalid feature
  record; RMSSD was still sent to clients in `STATE_UPDATE`.
- The coding-practice coach's mode resolver could still be driven by the
  strain load.
- `qualify_physiology` exited 0 whatever it measured.
- The documents called breathing rate, blink rate and eye-closure share
  "qualified", described a fusion property the code did not have, said
  calibration seeds the heart-rate and breathing references, and described
  the abstention on two participants as a signal below the noise floor when,
  for one of them in bright light, the pulse was mostly readable.

### Continuous integration

- The arm64 jobs of CI and of the release workflow run on `macos-15`. GitHub
  retired `macos-14`, which cancelled the arm64 Python gate on every run and
  kept the release workflow from starting, so no tag could produce a signed
  DMG. On `macos-15` the arm64 gate passed: 3,863 tests, coverage 72.03 %.

### Found by the first Intel gate run in six weeks

- Six History time-zone tests added in this release failed on the hosted Intel
  runner: their fixtures called `time.tzset()`, which that runner's Python
  build does not provide. The fixtures call it only where it exists; on macOS
  libc re-reads `TZ` for every local-time conversion. The three cost-ledger
  season tests, which had been skipped there for the same reason, now run.

### Dependencies

The dependency audit policy failed on all three ecosystems when this release
was prepared: advisories published after the 0.5.1 lock, and browser
exceptions that expired on 2026-11-22.

- Python: pillow 13.0.0, pyasn1 0.6.5, certifi 2026.11.20, setuptools 84.2.1,
  filelock 4.3.1, msgpack 1.2.4 and virtualenv 21.15.13 close 77 advisories.
  The declared security floors rise with them.
- Browser extension: vite 6.4.6 and vitest 4.1.12 close seven advisories. The
  eight exceptions for Svelte and the Parcel dev-server reporter, both pinned
  by Plasmo 0.90.5 (still its latest release) and absent from the shipped
  bundle, are renewed to 2026-12-22. Two exceptions whose advisories are no
  longer reported are removed.
- Editor extension: overrides move glob to 14.0.6, minimatch to 11.0.9 and qs
  to 6.17.1, and `@azure/msal-node` resolves to 7.2.3. All four are build and
  test tooling.
- Intel: Protobuf moves from 4.25.9 to 5.29.6, which closes `PYSEC-2026-1805`
  (CVE-2026-0994, fixed only in 5.29.6 and 6.33.5). MediaPipe 0.10.21, the
  last release with a macOS Intel wheel, declares `protobuf<5`; the project
  restates that release's requirements with the patched range. The Intel-only
  audit exception, which had expired on 2026-10-15 and kept the Intel audit
  step and therefore the Intel Python gate from passing on `main` since then,
  is removed. Every other platform keeps Protobuf 7.36.0. The real-model test
  asserts the new range on Intel.

### Documentation

- Add the [physiology qualification report](https://github.com/StevenWang-CY/cortex/blob/v0.6.0/docs/research/physiology-qualification.md),
  ADR 0008, which supersedes ADR 0001's camera exclusion, and
  [model card v3](https://github.com/StevenWang-CY/cortex/blob/v0.6.0/docs/model-cards/deterministic-support-v3.md); the v2.6.0 card
  is kept as the superseded behavior-only record.
- Align both READMEs, the contributor guide, documentation index,
  limitations, data flow, architecture, calibration, API, privacy, UI and setup
  guides, research protocols and local wiki with the 0.6.0 boundary. AGENTS.md
  rules 43–63 record the physiology, live-run, review and Intel lessons.

The camera physiology evidence and its limits are recorded in
[the qualification report](https://github.com/StevenWang-CY/cortex/blob/v0.6.0/docs/research/physiology-qualification.md).

## [v0.5.1] — 2026-10-11

### Correctness and numerical integrity

- Scale exponential smoothing by actual elapsed time while preserving the
  nominal 500 ms response. Constant evidence now produces the same smoothed
  score across sampling rates; clock-domain changes restart confirmation.
- Reject non-finite measurements and timestamps before they poison inference
  or serialize as valid-but-null observations. Validate smoothing and dwell
  settings; fusion abstains on unusable numeric measurements.
- Ignore duplicate/regressed source updates and restart telemetry warm-up
  after observation gaps. Register behavioral model `2.6.0` with regenerated
  implementation provenance; feature schema and heuristic weights stay unchanged.
- Return private, JSON-safe HTTP 422 validation details for malformed inputs,
  including NaN/Infinity, while preserving field locations and request IDs.

### Interface and integration

- Expire desktop live readings after ten seconds without a fresh update,
  including while hidden. Clear Advanced diagnostics on disconnect/stop and
  reject queued readings while a session is ending.
- Align desktop/browser camera readiness and pulse-range checks. Clear cached
  readings when the face or pulse evidence becomes unavailable; prevent
  malformed warm-up counters from reaching user-facing copy.
- Fit the pulse trace to its full supported range, clear it across missing
  evidence, use an opaque dashboard background and load the shared display
  fonts in both desktop hosts. Keep compact scrolling and the session footer.
- Reject oversized native messages immediately without waiting for an open
  input pipe to close; reject truncated framing and return a bounded error
  even when schema initialization fails.
- Make native-host browser tests select the locked project interpreter and
  isolate the user profile. Align browser metadata with the product's actual
  workspace-support purpose.

### Release and maintenance

- Clean up decoded credentials and partially configured signing Keychains on
  every setup failure, including Apple agreement/notarization errors. Write
  temporary credentials with owner-only permissions and register cleanup
  before creating the Keychain; exercise the actual workflow shell with fault
  injection for both notarization credential modes.
- Add `make verify` for the complete local release checks and make local
  Python auditing apply the same architecture-specific policy as CI. Reject
  stale audit reports after a failed refresh. Enforce the built browser bundle
  budget and deterministic replay explicitly in the release gate as in main CI.
- Record the package manager from the same project directory and Corepack
  selection used by the build; bound tool-version probes so metadata cannot
  hang behind an unresponsive command.
- Simplify the main README, refresh real UI captures with synthetic data, and
  update the model, interface and release documentation.

Evidence, release status and remaining validation boundaries are recorded in
[the 0.5.1 validation record](https://github.com/StevenWang-CY/cortex/blob/v0.6.0/docs/release/0.5.1-validation.md).

## [v0.5.0] — 2026-10-09

Version 0.5.0 carries two passes over the v0.4.0 source. The October
refinement, listed first, makes behavioral evidence honest about missing input
and missing time, and makes Stop, Review and the browser surfaces report what
actually happened. The September audit cycle that follows re-verified the
sixty-seven findings that survived adversarial review.

### Security — advisories published before the release

- Pin patched releases: `sharp` 0.35.5 (GHSA-wq5f-xc86-pv6w), `source-map-js`
  1.2.2 (GHSA-68fv-2mgg-jv7q), Vue 3.5.42 for Plasmo's dormant Vue transformer
  (GHSA-g2v6-rqmx-r4w6), and `handlebars` 4.7.10 (GHSA-8r5x-fm3f-whwj,
  GHSA-p8wg-vrv2-v86f, GHSA-xw65-4hp5-5hc7).
- Move the editor packager to `@vscode/vsce` 4.0.0, which globs with
  `tinyglobby` and so no longer reaches `braces`.
- `braces` (GHSA-vfj7-8cjw-p6xm) and `http-cache-semantics`
  (GHSA-ch52-4w7c-c8xp) have no patched release. Both are reached only through
  browser build and test tooling and never ship; they are carried as reviewed
  exceptions that expire on 2026-11-22.

### October refinement — correctness and reliability

- Qualify behavioral telemetry by actual mouse/keyboard source availability;
  restart exposure after acquisition gaps and require observed typing intervals.
- Reset temporal inference across discontinuities and ignore nonincreasing
  observations. Version the expanded measurement/fusion/smoothing provenance.
- Keep reading reminders behavior-only; use actual current editor/browser
  context for goal-drift evaluation and abstain when it is absent.
- Bound completed task diagnostics without retaining task results/tracebacks;
  bound cancellation waits while keeping unfinished children owned.
- Confirm browser Stop from the native process outcome, preserve the graceful
  receipt/restore window, serialize repeated requests, and expose retryable
  failure instead of declaring success after a fixed delay.
- Drain interrupted launch requests before stopping; prevent stale camera-enable
  callbacks and clear proposal presentation while retaining recovery records.
- Let the committed Quit event reach Qt after the recap flow; keep ordinary
  dashboard close distinct from Quit in both desktop hosts.
- Patch audited Python and VS Code dependency vulnerabilities within supported
  major versions; preserve reviewed browser build-tool exceptions explicitly.

### October refinement — interaction and visual refinement

- Share fresh, finite signal presentation across popup and Pulse Room, including
  newly opened surfaces; clear stale and disconnected measurements.
- Add persisted ambient-motion pause, complete hidden/reduced-motion/restore
  lifecycle, responsive resume cards, and keyboard-operable quiet-mode radios.
- Wrap desktop status/connection groups, preserve compact scrolling and pinned
  session/onboarding controls, and repair settings permission/schedule layouts.
- Add an explicit dashboard Review suggestion route with bounded lifetime and
  keyboard focus while preserving non-interruptive arrival.

### October refinement — documentation

- Align both READMEs, architecture, model cards, calibration, APIs, privacy,
  security, setup, UI and release guides with the implemented behavior.
- Refresh the local wiki, contributor guidance and documentation index; preserve
  commit-bound audit results and historical plans as historical evidence.
- Replace outdated README examples with inspected current UI captures, explicitly
  labeling synthetic fixtures and the limits of local build verification.

See the [implementation and verification record](https://github.com/StevenWang-CY/cortex/blob/v0.6.0/docs/implementation-2026-10.md)
for demonstrated defects, research decisions, acceptance evidence and limits.

### September audit cycle

A second full audit cycle over the v0.4.0 source. Thirteen review dimensions
produced findings that were each judged by two independent skeptics — one
arguing for refutation, one required to reproduce the defect by execution —
and only findings that survived both were acted on. Sixty-seven survived.

A second pass then re-verified every survivor against the *fixed* tree rather
than the audited one, and returned a verdict for sixty-five of them. Of those,
forty-seven are fixed here, one is recorded as a product decision rather than a
defect, and the remaining seventeen — all medium or low severity — were closed
in a second pass. Two survivors had received no verdict at all; since the
re-verification record does not say which two, all twenty-one outside its
still-live set were re-checked against the tree and every one is closed. So all
sixty-seven are now accounted for, with the evidence for each in Section 31 of
`IMPLEMENTATION.md`.

Three things are worth stating plainly before the list. The audit's own
proposed fix for the most serious finding was measured and found wrong, and the
implemented fix differs from it — as does the fix for a second physiology
finding, where the obvious repair cost measurable sensitivity and a less
obvious one cost none. Three fixes made earlier in this same cycle turned out
to close only part of their defect, and were completed after a re-verification
pass ran against the fixed tree rather than the audited one. And the research
phase that was meant to ground the physiology work hit a usage limit and
produced nothing for that track, so the thresholds below come from measurement
against this pipeline rather than from literature.

### Fixed — physiological signal integrity

* **Signal-free video no longer publishes a heart rate.** The publication gate
  tested only a composite quality score whose acquisition terms — motion and
  face coverage — contribute 0.25 of a possible 1.0 on their own, so a still,
  fully visible face cleared the 0.30 threshold before any cardiac evidence was
  considered. Every signal-free window published a rate read out of noise.
  Measured over 2,400 windows spanning white, 1/f and drift nuisance: 100%
  before, none after. The gate now tests signal presence on the raw spectrum
  (in-band SNR in decibels, a normalised spectral quality index, and the share
  of in-band power at the selected peak). Normalising SNR to [0,1] is what
  destroyed the discrimination — the decision range compresses into the middle
  of the scale and averaging dilutes it — so the threshold is on raw decibels.
  The two thresholds it needed already existed on `RPPGSignalConfig` and were
  read only by a shadow estimator; the published path was built without them.
* **Bradycardia is no longer reported at double or triple the true rate.** The
  analysis band starts at 0.7 Hz (42 BPM), so a slower fundamental is removed
  by the bandpass while its harmonics survive: 35 BPM published as 69.9, 40 as
  80.1, and — after the octave alone was guarded — 42 as 124.8. The evidence
  needed to tell them apart survives *before* the bandpass, so it is now
  recovered from a wider view of the same waveform. Rates at or below the band
  edge are withheld with an explicit reason rather than doubled.
* Peak-concentration and SNR thresholds are deliberately not set as tight as
  they could be. Tighter values discard genuine low-amplitude pulses for a
  specificity gain indistinguishable from noise at the sample size measured.
  The residual, and why closing it needs temporal hysteresis rather than a
  stricter per-window threshold, is documented.

### Fixed — privacy

* **An untrusted workspace could turn on editor-content sharing.**
  `cortex.shareEditorContent` defaults to on and sends the visible code of the
  active file to the daemon. It and `cortex.shareUntitledDocuments` were
  window-scoped and absent from the untrusted-workspace restriction list — only
  the daemon URL was protected — so a repository could raise either from its
  own `.vscode/settings.json`. Both are now machine-scoped and restricted.
* **A second egress path bypassed the privacy boundary.** The activity
  summarizer built an Anthropic client directly and sent the raw window title,
  position and a 200-character workspace snapshot with no consent gate and no
  sanitisation, from installs that had never enabled external context.
  Reproduced: the captured request body contained a verbatim AWS secret key and
  the user's home directory path. It now applies the same disclosure gate and
  the broker's own redaction, and an architectural test pins that only three
  modules may construct a provider client.
* The test suite read the developer's real preferences. `QSettings.fileName()`
  follows `$HOME` into the sandbox, which made it easy to miss, but the macOS
  backend answers reads from `cfprefsd` keyed on the domain.

### Fixed — user-visible promises

* **"Pause all sensing" now means it.** It was armed with a 240-minute quiet
  window while every surface reported an indefinite pause, so interventions
  resumed after four hours; and the daemon rebuilt its quiet state as "off" on
  every restart, so a restart resumed sensing and turned the camera back on by
  itself.
* **Undo reports what actually happened.** Both surfaces reported success
  unconditionally — one discarded `chrome.runtime.lastError` explicitly — the
  background handler had no failure path at all, and the per-action reversal
  swallowed each failure and returned success. A partial undo now names its
  count and leaves Undo available for a retry.
* A focus-break reminder suppressed by quiet mode, pause or cooldown was
  consumed rather than deferred, so the user lost it for the whole interval.

### Fixed — correctness and robustness

* Unauthenticated requests are refused before their body is read. Auth was a
  route dependency, and FastAPI runs those only after the router has buffered
  and JSON-parsed the body.
* The browser and editor transaction journals bounded each retry counter's
  value but never the number of counters, while the reader rejected the whole
  journal above the cap and threw rather than repairing — so past that point
  every apply and restore failed permanently.
* In the bundled app the shipped `.env` overrode the user's own, because the
  file list was ordered as if the first entry won.
* Waking the MV3 service worker could write an empty snapshot over the stored
  session.
* An intervention plan was discarded whole when any nested text field ran long,
  burning every retry — each one billed — before falling back.
* The system prompt told the model tab indices ran `[0, N-1]`; the rendered
  list is a prioritised subset carrying original indices, so a compliant model
  renumbered onto a different tab.
* A discontinuous switch-rate ramp stepped 0.25 → 0.50 across an infinitesimal
  input change; the same-category tab discount had no production caller and
  could never apply; a near-zero mouse baseline saturated the feature
  permanently.
* The last wall-clock timing decision in the state engine is gone, and with it
  a subtraction that mixed epoch and monotonic time.
* The Connections panel ran a 30-second subprocess on the Qt main thread.
* `anthropic` was pinned `>=0.39.0` while the code imports a symbol added in
  0.91.0; `AsyncAnthropicBedrockMantle` fails to import on everything in
  between, taking the planner down even for users on the direct provider.
* A non-native Qt platform segfaulted the shell: `winId()` is only an `NSView`
  pointer under the cocoa plugin.
* Retention could delete everything on a negative configured value; nightly
  diagnostics grew without bound and were reachable by no deletion path; and
  user-owned exports, correctly exempt from the retention sweep, were reachable
  by no erase path either.

### Fixed — windows, teardown, and the promises they make

* **Closing the dashboard no longer quits Cortex.** `lastWindowClosed` fires on
  any close of the last visible window, including the ordinary macOS red
  button, and regardless of `setQuitOnLastWindowClosed(False)` — so the close
  button ended the session and made the tray's own "Dashboard" item
  permanently unreachable. On macOS the red button and ⌘W are the same
  gesture, so there was no way to put the window away without quitting. Close
  hides; quit is hooked where quit happens.
* **The camera cannot be reopened during shutdown.** Capture is stopped early
  in teardown but the WebSocket command surface stays up through roughly
  eleven seconds of bounded waits, and neither the quiet-mode toggle nor a
  settings apply had a stop gate — so the camera light could come back on
  while Cortex was quitting.
* **A restarted desktop shell can apply settings again.** The daemon kept one
  process-global settings-version high-water mark and routinely outlives the
  shell, whose counter restarts at zero. After a few applies and a shell
  restart, every subsequent apply was dropped for the daemon's whole life —
  silently, because the dialog persisted the file and reported success either
  way. A dropped apply now replies with the reason.
* **A colour-blind palette survives a restart.** It applied live but was
  written only by Apply, and the live recolour is exactly the cue that says no
  Apply is needed.
* **A failed session export says so.** It was caught, logged at WARNING, and
  otherwise indistinguishable from success.
* **Quiet-mode escalation can come back down.** Persisting the counter was
  right; leaving it monotonic meant a user who once reached the maximum quiet
  window stayed there for the life of the install. An accepted suggestion now
  walks it back one step.
* **A concurrent restore is no longer orphaned.** The shutdown sweep removed
  still-pending restore waiters, so arriving receipts could never complete
  them and the caller reported "unverified" for a transaction that had
  durably restored.

### Fixed — signal and extension correctness

* **POS no longer fabricates the last 0.4 s of every waveform.** The
  overlap-add stride loop never reached the tail and the symmetric Hann taper
  is zero at both ends, so 14 of 300 samples at the default rate — including
  the entire most recent 0.43 s — kept the allocator's exact 0.0 and reached
  the quality metrics as if they were measurement. The boundary treatment was
  chosen by measurement: the obvious fix removes the zeros but costs real
  sensitivity (McNemar p = 0.004 over 1,500 paired windows); the one shipped
  costs none (p = 0.61).
* **The browser context describes one page, not two.** With more than one
  window open, the active-tab title and URL could come from a different window
  than the page excerpt, and the prompt builder presented them as the same
  page.
* **The unread-recap badge survives a service-worker restart.** The toolbar
  badge persists across an MV3 eviction; the record deciding what it should
  say did not, so the first dismissal after a restart cleared it.

### Fixed — gates that were not enforcing anything

* **Coverage is measured.** `fail_under = 85` had never run: nothing passed
  `--cov`, and the canonical gate runs from the repository root where coverage
  finds no configuration at all — which is also why test modules were never
  omitted from the denominator. Measured source coverage is 68.79 %, now
  enforced at a floor of 68.
* **The extension bundle guard measures the whole bundle.** It budgeted a
  hand-maintained file list and waved through every other directory, so a
  refactor moved 32 % of the shipping source outside it and the guard stayed
  green while its own aggregate was 13 % over. Sources are discovered now, and
  CI measures the real built bundle rather than only a source proxy.
* **The icon pipeline's fatal guard can fire.** Its two conditions were
  mutually exclusive and its third was unreachable, so a failed icon render
  produced a brand-less build and exit 0.
* **The published checksum command works.** Downloaders were told to run a
  command that exits non-zero on a correct download.

### Fixed — controls that did nothing

* **The four "debug logging" checkboxes now produce debug logging.** Settings
  renders them under "Verbose logging for support. Leave these off unless
  asked." They were persisted and sent to the daemon, and the daemon had no
  branch for any of them, so a support engineer could ask a user to tick one
  and receive exactly the same log as before. Each now raises its subsystem's
  logger to `DEBUG`, and switching one off restores inheritance rather than
  pinning `INFO` — otherwise "off" would make a subsystem quieter than the
  rest of the app.
* **The zombie-reading intervention asks for something that can happen.** Its
  template requested three fields the closed draft schema cannot express and
  told the model the screen would blur until the user answered a question
  correctly. Neither was ever possible: the structured-output grammar cannot
  emit those fields, and the frame that would present a quiz is a
  compatibility sink with no page receiver, because blocking a page is a
  mutation and mutations need an authorization and a restore path first. The
  plan the user actually saw was written for an intervention that never
  occurred. It now proposes a concrete way back into the material they are
  reading.
* **Head-pose estimation follows the camera's real geometry.** The pinhole
  intrinsics were built once from the configured frame size while the capture
  service already rebinds the camera identity to the delivered one. Measured
  at configured 1280×720 against a delivered 640×480: 13.4°–15.8° of total
  angular error, including a +5.4° pitch offset at the neutral pose — the
  pose calibration records and the posture proxy measures flexion against.
  After the fix, 0.000°.

### Added

* `CORTEX_DEBUG__RECORD_FULL_STATE_STREAM`, which makes the session recorder
  write every state tick rather than only transitions. The offline replay
  harness needs the full stream to rerun a session faithfully; it previously
  required editing a class attribute in source. Also flippable live, so a
  capture can be armed mid-session.
* A pre-routing capability gate, a signal-presence gate and a sub-harmonic
  audit for the pulse pipeline, and a peak-concentration term — each with the
  measurement that chose its threshold recorded beside it.
* Coverage for the extension's central behaviour: that an intervention
  actually injects the overlay. The whole worker-to-page path could previously
  be deleted with the suite green.
* Source-coverage enforcement in the canonical Python gate, and a real
  built-bundle size check in CI.
* Tests that assert the repository's declared gates actually execute — the
  check that would have caught two of the findings above years earlier.

### Changed

* Deterministic support model `2.1.1` → `2.4.0`. Three changes altered scoring
  rules, and the provenance gate required a re-declaration rather than a
  regenerated hash each time. The model card records each one.
* Pulse algorithm identity `pulse-v2/2.1.0` → `pulse-v2/2.3.0`, and the POS
  backend `pos/2.0.0` → `pos/2.1.0`.
* The TCC permission polls in Settings and Onboarding start when their window
  is shown rather than when it is constructed. Both windows are built eagerly
  at startup, and a window never shown never receives the hide event that was
  supposed to pause them.

### Known limitations

* The suggestion card's action buttons remain mouse-only. Making them reachable
  needs a system-wide hotkey and the macOS Accessibility permission — a product
  decision with a privacy cost, not a defect fix.
* Source coverage is 68.79 %, not the 85 % the repository used to claim.
  The floor is now real and ratchets upward; closing the gap is ordinary work,
  not a configuration change.
* The shipped extension bundle is 263,803 bytes gzipped, above the 250 KB
  figure earlier documentation quoted. That figure was calibrated in 2026-08
  against a smaller bundle; the ceiling now reflects what is measured.
* The four completed research tracks are **unreviewed**: the peer-review stage
  hit a usage limit. Their proposals are recorded but none were implemented as
  validated, and the one defect found among them was verified from scratch
  before it was fixed.

## [v0.4.0] — 2026-09-05

This release follows a complete re-audit of the v0.3.15 source and of the
artifact it produced. Every gate had passed while the shipped app was a
background-only process, the extension overlay threw on every real
intervention, the LLM path could not succeed on current models, one inference
state was unreachable, and the stop chain signalled the browser's own
processes. The full record, including the verified findings, the decisions
taken, and the rejected alternatives, is Section 30 of `IMPLEMENTATION.md`.

### Fixed — packaging and release

* The macOS bundle is a foreground application again. PyInstaller inherited
  `console=True` from the native-host executable and marked the app
  `LSBackgroundOnly`; the spec now sets it explicitly and the release verifier
  rejects any background-only or UI-element plist.
* The app itself is notarized and stapled before it is imaged, then the DMG;
  nested libraries are signed without entitlements; notarization has a bounded
  timeout; stale evidence directories are reset before a build; the mounted
  smoke test runs with an isolated `HOME`.
* The publish workflow supports two truthful assurance tiers (ADR 0007). A
  self-attested release needs one validated hardware record per architecture
  the maintainer owns, the five core cases passed, and every other case
  recorded as `passed` or `not_run` with a reason. The release body carries an
  Assurance section naming the tier, the hardware-verified and CI-only
  architectures, and the absence of an independent reviewer.
* Dependency-audit exceptions were re-reviewed with dated reasons and
  mitigations; the wiki is published from `wiki/` as an orphan history.

### Fixed — runtime, stop flow, and persistence

* Stopping Cortex no longer signals browser or editor processes. PID discovery
  uses listening sockets only, an anchored process pattern, and the daemon's
  own pidfile; graceful `/shutdown` is sent with the capability token and the
  daemon is given a bounded wait before any signal.
* `/health` is cheap and database-free and reports readiness; integrity probes
  stay behind the token; `/metrics` requires the token; rate-limit budget is
  consumed only after authentication.
* A shipped migration file whose hash drifted no longer refuses to start
  existing installs; the hashes are pinned in tests instead.
* Session history is kept for 180 days inside the storage budget (was seven
  days); session recordings are transition-only, `0600`, and created lazily.
* AppleScript names from project files are validated; token files are created
  with `0600` from the first byte; calibration commits, token reads, and log
  reads no longer block the event loop.

### Fixed — inference, triggers, and interventions

* Under-engaged (HYPO) support is reachable: inactivity is measured from the
  last input event instead of being capped at the telemetry window.
* A zero mouse-variance baseline can no longer raise on every tick.
* The trigger dwell measures time above the gate, not the age of the label,
  and the estimate exits to `unknown` below the exit threshold.
* The configured suggestion threshold is honoured below 0.75.
* Every intervention surface, including zombie-reading, rabbit-hole, and
  LeetCode cues, passes through one shared interruption gate (enabled flag,
  quiet mode, receptivity, hourly cap, cooldown) and is recorded.
* Repeated dismissals produce a visible, time-boxed pause with a stated resume
  time instead of a persisted model that could lock suggestions off.
* Weekly-schedule quiet slots are honoured; receptivity-blocked decision
  points are recorded; camera presence no longer gates eligibility.
* Special-path planner calls are bounded; restore retries back off per
  intervention and never block the state loop; the transaction journal is
  bounded.
* Evaluation corrections: late window finalisation is censored, the reward
  no longer penalises delivery by construction, nightly diagnostics cover the
  completed local day, delivery is marked before the send, helpfulness
  tracking closes on natural recovery.
* Telemetry corrections: switch-rate counting, provenance windows, and
  transition-only session reports.

### Fixed — signal pipeline

* The pulse spectrum analyses the whole 10 s window (Welch parameters had
  discarded the last two seconds of every window).
* Head-pose convention corrected so a frontal face is (0, 0, 0) and looking
  down is positive pitch; posture uses wrapped deltas and calibration a
  circular mean. Existing calibration profiles are invalidated automatically.
* Window readiness counts scheduled observations, so steady low-frame-rate
  cameras become ready; brief face losses no longer discard the RGB buffer,
  beat ledger, and blink history.
* The head-jitter quality term uses a real unit; CHROM is de Haan & Jeanne
  (2013); the library HR estimator no longer quantises to 6 BPM; the HR prior
  ages; heuristic bounds are no longer labelled 95 % confidence; readiness
  reasons are exposed to the UI.

### Fixed — LLM planning and privacy

* Requests carry no sampling parameters (current Claude models reject them),
  use structured outputs against a draft schema of model-authored fields only,
  check `stop_reason`, and treat 400/404/422 as terminal with distinct
  fallback reasons; the circuit breaker is per tier.
* Model catalogue and pricing updated (`claude-sonnet-5` default,
  `claude-haiku-4-5` fast, `claude-opus-5` deep); cache reads are priced at
  0.1×; Bedrock uses the Mantle client with the token passed explicitly.
* Cancelled calls record their real usage and release their concurrency slot;
  the daemon's wait is aligned with the planner's worst case.
* Code reaches the model without doubled braces; every absolute path is
  minimised; only the catalogued state fields leave the broker; degenerate
  output is rejected; first-run BYOK no longer needs a restart.

### Changed — desktop app

* "View full report" no longer quits the app; ending a session and quitting
  are separate, and the destructive control names its consequence.
* Windows pin the light appearance until the dark palette is wired, so dark
  mode is readable.
* The intervention overlay is a non-activating notification anchored to the
  cursor's screen with Cmd-modified shortcuts; it no longer steals focus or
  reacts to a stray key.
* Indicators are truthful: connectivity uses the info colour, status rows
  carry text and accessible names, unmeasured counters are hidden, the palette
  control works or is gone, onboarding completion reflects real grants.
* Visible focus rings, Escape routes, a scrolling Settings window, a floating
  toast, inline connection checklists, correct contrast for status text, and
  consumer vocabulary throughout.

### Changed — browser extension

* The overlay renders real `MicroStep` objects; a schema-typed fixture keeps
  it in step with the wire contract.
* Dark mode: primary buttons and glass surfaces use the new inverse-label
  token; every text/background pair is tested at 4.5:1 in both schemes.
* One apply state machine (`pending`, `applied`, `partial`, `failed`) shared by
  the popup and the overlay, with Undo and honest failure copy.
* Overlays are removed on restore, timeout, and the dismiss command; Escape
  is scoped to the panel; timeouts report `expired`, not `dismissed`.
* `bookmarks` and `webNavigation` permissions, the unauthorisable "Tab
  closing" switch, the lockout dead code, and dead message senders are gone.
* Version skew is a dismissible banner; the native host is probed sparingly;
  Stop asks for confirmation; localhost dev servers are not tracked; the
  new-tab override has an opt-out.
* One token sheet (light and dark) for every injected surface; consumer copy;
  motion follows the transition contract.

### Changed — VS Code extension

* `cortex.daemonUrl` is machine-scoped and loopback-only, and restricted in
  untrusted workspaces; the panel has a nonce CSP.
* Connection state is truthful: connected only after `AUTH_OK`, a missing
  token names its path, protocol errors offer Retry.
* Micro-step toggles patch the panel instead of rebuilding it; "Why" details
  handle timeouts; the view survives being hidden; fold commands validate
  their arguments and are hidden from the palette.
* Terminal capture, the inline-suggestion commands, and four dead senders are
  removed; editor content sharing is limited to file documents and can be
  turned off; the panel uses VS Code theme colours.

### Documentation

* `IMPLEMENTATION.md` Section 30 records the audit, findings, decisions, and
  verification for this cycle; ADR 0007 records the tiered release gate.
* Wiki pages live in `wiki/`; Troubleshooting is split into installed-app and
  source-checkout guidance and no longer describes camera-driven
  classification; the API documents list the complete message catalogue and
  the real lifecycle states; the adapters guide matches the shipped protocol.

## [v0.3.15] — 2026-08-30

This patch supersedes the staged `v0.3.14` candidate after an installed-app
exercise exposed that both Chrome and Edge could find the native-messaging
manifest but could not execute a working Cortex host. The desktop application
was not repeatedly launched while diagnosing this correction, so local camera
hardware was not activated.

### Fixed

* Packaged releases now include a dedicated, signed, self-contained
  `CortexNativeHost` executable. Browser integration no longer depends on a
  Homebrew, Xcode, system, or project-virtual-environment Python installation.
* Schema and configuration package façades now load public exports lazily while
  shipping matching type stubs. This removes the unrelated application graph
  from each short-lived native-host process and keeps cold protocol probes
  inside the browser diagnostic budget.
* The packaged installer points each manifest directly at
  `/Applications/Cortex.app/Contents/MacOS/CortexNativeHost`. It rejects a
  missing/non-executable helper and requires a real little-endian framed
  `status` round trip before and after manifest installation.
* Chrome and Edge installation are target-specific. Each browser receives
  only its fixed release origin and the validated Cortex extension IDs found
  in that browser's own profiles; IDs discovered in one browser no longer
  widen the other browser's allowlist.
* Manifest writes are atomic and mode `0644`. Runtime verification requires
  the canonical host name, `stdio` transport, an exact trusted absolute path,
  an exact browser-local origin set, executable permissions, and a valid
  protocol response. A stale file's mere existence never reports success.
* Profile discovery covers every `Profile *` directory, validates Chromium
  extension-ID syntax and nested preference types, and recognizes the fixed ID
  even when Chromium stores a localized `__MSG_*` manifest name.
* The browser extension now uses one native-messaging client with command
  matching, runtime response decoding, bounded timeouts, and
  `runtime.lastError` reads inside the callback where Chromium guarantees it.
  Status, launch, stop, authentication, and dashboard commands share that
  boundary.
* Native-host diagnostics moved to `~/Library/Logs/Cortex/native-host.log`,
  mode `0600`, with a 512 KiB active-file limit and two bounded backups. This
  replaces the unbounded failure loop that produced a 61 MB legacy log during
  the v0.3.14 incident.

### UI and release integrity

* Desktop browser cards distinguish “Browser found” from connected state.
  Connect targets exactly Chrome or Edge, surfaces the failing layer, copies
  the correct unpacked-extension path, and gives exact `Cmd+Shift+G` and
  mandatory `Cmd+Q` restart steps.
* Verify reports browser-bridge protocol, extension-profile detection, and
  daemon reachability separately. It claims readiness only when all locally
  observable layers pass and names the extension popup as the authority for
  live WebSocket state.
* Packaged release verification now requires the helper in the mounted DMG,
  the same architecture as the GUI executable, a valid nested signature, and
  a hardware-free framed status exchange. It also rejects camera, audio-input,
  or Apple-events entitlements on the browser helper. Production notarized
  builds cannot skip the existing GUI startup probes.
* Regression tests cover malformed and cross-command responses, timeout and
  Chromium error paths, untrusted manifest targets, browser-local allowlists,
  localized fixed-ID discovery, targeted installation, log bounds, desktop
  no-false-success behavior, and the actual packaged protocol.

## [v0.3.14] — 2026-08-30

This patch supersedes the immutable `v0.3.13` tag. Its locked pre-release gate
and ARM64 production candidate passed, but the Intel host returned
`hdiutil: create failed - Resource busy`; the dual-architecture draft stage was
therefore skipped and no release was created.

### Fixed

* Canonical DMG creation now retries a bounded three times only for recognized
  transient host errors (`Resource busy` or temporary unavailability), with
  linear backoff and per-attempt evidence transcripts.
* Non-transient `hdiutil` failures still fail immediately, partial DMG output is
  removed after every failed attempt, and success without an actual output file
  is rejected.
* `hdiutil` runs in verbose mode and recognizes macOS `EBUSY`/`EAGAIN` numeric
  return diagnostics as well as English markers, so retry classification does
  not depend on the builder account's display language.
* Focused tests cover transient recovery, partial-output cleanup, exact command
  construction, non-transient fail-fast behavior, and bounded exhaustion.

## [v0.3.13] — 2026-08-30

This patch supersedes the immutable `v0.3.12` tag, whose release workflow
failed closed before signing or artifact creation. The application, camera,
and UI/UX refinements remain unchanged from the fully reviewed candidate.

### Fixed

* The release-only dependency-policy gate now supplies the required
  machine-readable `--summary-out` path to every Python, browser, and VS Code
  audit-verifier invocation.
* Repository contracts now reject any workflow that invokes the dependency
  audit verifier without one summary output per call. This prevents ordinary
  CI and tag-only release workflow arguments from drifting again.

## [v0.3.12] — 2026-08-29

This patch is a fresh release candidate built on v0.3.11. It focuses on the
remaining privacy-sensitive camera-selection boundary, cross-surface UI/UX
contracts, and a stricter tag-to-publication chain. It does not relabel or
reuse an older artifact.

### Fixed

* macOS camera selection no longer asks a local LLM to infer which device is
  built in. Cortex now consumes AVFoundation's explicit
  `isContinuityCamera`, `isConnected`, `deviceType`, and `uniqueID`
  properties from the exact device array indexed by OpenCV.
* The raw AVFoundation unique ID is never logged or retained. A one-way
  SHA-256 device key gives calibration and observation boundaries a stable
  physical identity even when an iPhone connection reshuffles indices.
* Automatic and configured camera paths exclude Continuity Camera,
  disconnected, unnamed, and unverified devices before OpenCV. The mandatory
  post-warm-up enumeration rejects a device that changed identity while the
  handle opened.
* Onboarding uses the same explicit Continuity descriptor as capture instead
  of a weaker localized-name heuristic.
* The browser lockout is a complete keyboard modal: it has a labelled timer,
  deterministic initial focus, Tab containment, Escape, and focus restoration.
  Non-modal intervention and coach surfaces expose region semantics without
  stealing the user's editing focus. Its countdown now updates the real
  labelled timer node instead of a nonexistent legacy ID.
* Pulse Room glass controls honor `prefers-reduced-transparency`; recent
  activity cards expose list/list-item/link semantics; popup transitions name
  `background-color` rather than animating a shorthand; React tests use the
  supported `act` API. Its ordinary canvas now cancels while the tab is hidden
  and resumes through one idempotent frame owner.
* Desktop and VS Code breathing pacers now honor Reduce Motion with a static,
  countdown-free `Breathe at your pace` frame. The editor owns one cancelable
  animation-frame loop and stops it while its webview is hidden; a
  screen-share-suppressed desktop intervention hides any prior private card
  and owns no hidden presentation timer.
* The full-screen breathing break no longer withholds its exit for 60 seconds.
  `End early` is visible on the first frame, Escape always exits, and the
  overlay plus exit control expose assistive-technology descriptions.
* The desktop intervention footer no longer clips all three escape controls at
  its shipped 460 px width. Concise equal-width labels keep full meanings and
  shortcuts in accessible descriptions/tooltips, with an offscreen text-fit
  regression.
* Desktop documentation now matches the crash-safe implementation: Qt's
  content view is retained and receives a native system tint. It no longer
  claims that an `NSVisualEffectView` is installed after that approach was
  shown to orphan packaged windows.
* Cache-only SHA-1 use was replaced with SHA-256. Legacy persisted MD5 key
  derivations are explicitly marked `usedforsecurity=False`, eliminating
  ambiguous high-severity static-analysis findings without breaking stored
  identities.
* The real Python native-host contract tests have bounded subprocess cleanup
  and a realistic per-test budget, avoiding load-dependent false timeouts.

### Release integrity

* A release tag must resolve to a commit reachable from `origin/main`.
* The tag gate now reruns browser TypeScript, all browser tests, Chrome and
  Edge production bundles, VS Code lint/compile/tests/package, and all three
  dependency-audit policies before any signing job can start.
* GitHub attestations now cover each standalone architecture checksum manifest
  as well as both DMGs and evidence bundles. Public promotion independently
  verifies all six reviewed subjects against the exact tag commit.
* Process-global legacy Qt stubs remain isolated from the parent pytest
  process in both canonical Make targets.

### Verification boundary

* Camera safety is tested with synthetic AVFoundation descriptors and mocked
  OpenCV handles; the refinement does not open a local physical camera.
* The packaged headless probe now returns before onboarding can enumerate
  AVFoundation devices, and the release verifier fails on any camera-discovery
  or camera-open marker. Camera-disabled evidence therefore means zero device
  discovery as well as zero capture.
* Ruff, strict mypy over 523 source files, a verified 285-member wheel, and the
  complete camera-free Python suite (2,703 passed / 3 documented skips) pass.
  Browser TypeScript, 253 tests, and Chrome/Edge MV3 builds pass; VS Code lint,
  compile, 32 tests, and VSIX packaging pass. Schema/config/version/design/link
  contracts, deterministic evaluation, and all dependency policies pass.
* The final exact-commit hosted CI, dual-architecture signed/notarized artifact,
  public-redownload, and clean-machine manual gates remain mandatory before
  this entry can describe a public release.

## [v0.3.11] — 2026-08-26

This patch supersedes the unpublished v0.3.10 candidate after its required
quarantine-aware Finder install, clean shutdown, and second Finder launch
exposed an intermittent AVFoundation stream stall. The app and control plane
remained healthy, but the already-validated camera handle returned no further
frames. v0.3.10 had no reopen path, so it could remain alive while sensing was
offline.

### Fixed

* One dedicated camera thread now owns the complete backend lifecycle: live
  enumeration, open, warmup, configuration, reads, recovery, and release. An
  opened AVFoundation handle is no longer transferred between unrelated worker
  threads after startup.
* Sustained read failure is bounded by both count and elapsed time. This closes
  the real case where each failed AVFoundation read blocked for roughly one
  second and stretched a nominal 30-frame threshold to about 30 seconds.
* A stalled handle is released and reopened through cancellable capped backoff.
  Every attempt re-enumerates current devices and repeats post-open Continuity
  Camera rejection; a new source-instance identity resets downstream temporal
  buffers.
* macOS camera discovery now fails closed when no device identity can be
  enumerated. Cortex no longer probes anonymous indices that cannot pass the
  mandatory identity check and could briefly wake Continuity Camera.
* Known Continuity Camera and unnamed identities are removed before candidate
  generation. Post-open verification no longer trusts a cached pre-open name
  when the live AVFoundation identity cannot be resolved.
* Reopen success is not declared when a handle merely opens. Capture remains
  stale until the replacement source delivers a real frame, and shutdown can
  interrupt backoff/warmup without blocking the event loop.
* `FrameMeta.frame_available` distinguishes a fresh missing observation from a
  fresh pixel frame. Missing scheduler events no longer make
  `capture.frames_flowing` appear true.
* Dynamic stale and recovered transitions now reach the service registry,
  typed runtime status, desktop/WebSocket state, and `/health`. Health exposes
  `capture_stale`, reopen attempts, and frame-confirmed recovery successes.
* Failed-read logging is rate-limited while stall/recovery transitions retain
  structured diagnostics.
* The legacy process-global PySide6 stub suite now runs behind a subprocess
  boundary. Real-Qt accessibility, onboarding, dashboard, overlay, and
  settings tests are no longer dependent on collection order.
* The VS Code extension's previously non-runnable `lint` script now has a
  locked flat ESLint/TypeScript-ESLint configuration. Lint is enforced in both
  pull-request CI and the tag release gate.

### Verification

* Camera-free regression tests prove single-thread backend ownership,
  release/re-enumerate/reopen, retry after a failed verified-device lookup,
  elapsed-time detection, cancellable backoff, responsive blocked-read
  shutdown, stale-until-frame semantics, and honest state/health projection.
* The complete Python suite passes with 2,681 tests and three documented
  dataset/tool-availability skips; the isolated legacy Qt child suite passes
  all 64 tests. Ruff, strict mypy (522 files), browser tests/type/builds, and VS
  Code tests/lint/compile/package are clean.
* No additional local Cortex launch or physical-camera access is performed
  without explicit user permission. The final Finder/live-camera exercise
  remains a mandatory manual publication gate.

## [v0.3.10] — 2026-08-26

This patch supersedes the unpublished v0.3.9 candidate after its required
quarantine-aware Finder mount exposed an incomplete installer layout. The
v0.3.9 ARM artifact was correctly signed, notarized, stapled, checksummed,
attested, and capable of a healthy packaged startup, but its DMG contained only
`Cortex.app`; GitHub's clean runner used the supported `hdiutil` path, where the
optional `create-dmg --app-drop-link` side effect never runs. The candidate was
cancelled before a draft or public release could be staged.

### Fixed

* The DMG staging directory now deterministically contains both `Cortex.app`
  and an `Applications -> /Applications` symlink before image creation. The
  release now uses one built-in `hdiutil` builder locally and in CI; optional
  tool availability can no longer change the installer or its
  signature-preservation behavior.
* DMG volume labels now include the release version. This prevents a prior
  quarantine-aware Finder exercise from colliding with the next candidate's
  exact `/Volumes/.../Cortex.app` identity under macOS System Policy.
* The canonical macOS artifact verifier now mounts the image read-only and
  fails closed unless `Applications` is a symlink whose exact target is
  `/Applications`. A mountable, signed, notarized one-icon DMG can no longer
  pass release verification.
* Release-tooling regression coverage proves builder ordering, accepts the
  correct drag target, and rejects a missing shortcut, a directory masquerading
  as the shortcut, and a link to the wrong destination.

### Release process

* The exact v0.3.9 ARM candidate now serves as a negative regression fixture:
  the strengthened verifier rejects it with `DMG does not contain the required
  Applications symlink`.
* Native `hdiutil` and optional `create-dmg` construction were exercised with
  minimal fixtures while selecting the canonical path; only the built-in
  `hdiutil` path remains in release code. v0.3.10 must still repeat all source,
  dual-architecture signing/notarization, evidence, Finder installation,
  independent review, protected publication, and public-redownload gates.

## [v0.3.9] — 2026-08-26

This patch supersedes the unpublished v0.3.8 candidate after its required real
Finder install exposed a packaged in-process state-contract gap. The app no
longer disappears after launch, and an unavailable camera is now represented
truthfully and recoverably on the desktop surface. The deterministic support
algorithm, evidence thresholds, intervention authority, and privacy semantics
are unchanged.

### Fixed

* Desktop and WebSocket consumers now share one typed `STATE_UPDATE` payload
  builder. The in-process DMG path no longer omits `capture`, `store`, source,
  probability, timestamp, or sequence fields from a separately maintained
  hand-written projection.
* Capture-start failure now reaches in-process desktop subscribers as well as
  browser/editor WebSocket clients. A missing, denied, or restricted camera
  grant renders “Camera offline” instead of the false warm-up message “Reading
  your pulse…”.
* The camera-offline health banner includes a direct, keyboard-accessible
  “Open Settings” recovery action. Users no longer have to discover the Cortex
  menu-bar item before restoring sensing.
* Expected macOS permission states are logged as an explicit degraded hardware
  condition without a misleading exception traceback. Unexpected capture or
  MediaPipe initialization failures retain full error diagnostics.
* Regression coverage now exercises the actual local publisher, asserts
  monotonic public/private sequences, verifies capture-health parity, proves
  the synthetic stale event reaches the packaged bridge, and tests the
  contextual Settings action.

### Release process

* v0.3.8 remains an immutable unpublished candidate with its signed/notarized
  artifacts and evidence preserved. v0.3.9 receives a fresh source tag,
  dual-architecture build, notarization, attestations, Finder install/open/quit
  exercise, manual architecture records, protected publication, and public
  redownload verification; no v0.3.8 artifact is relabeled.

## [v0.3.8] — 2026-08-26

This patch supersedes the immutable v0.3.7 release candidate after its native
arm64 and Intel packaging jobs exposed two independent release-finalization
races. Both artifacts passed Developer ID signing, Apple notarization, and
stapling; the Intel app also reached a version-matched healthy core before its
terminal Qt cleanup race was detected. No v0.3.7 release was published. The
support algorithm, evidence thresholds, intervention authority, and privacy
semantics are unchanged from v0.3.7.

### Fixed

* DMG verification no longer gives a mounted read-only volume to Python's
  recursively deleting `TemporaryDirectory`. A transient `hdiutil detach`
  failure previously caused tempfile cleanup to walk into
  `Cortex.app/Contents/_CodeSignature/CodeResources`, replacing the useful
  detach condition with `[Errno 30] Read-only file system` and failing the
  release after notarization.
* Read-only verifier mounts now have an explicit lifecycle: three bounded
  normal detach attempts, one bounded forced detach for the disposable image,
  a kernel-visible mount-state check, and empty-directory-only cleanup after
  detachment. A volume that remains attached fails closed with the mount path
  and final diagnostic; release code never recursively removes or traverses it.
* Partial `hdiutil attach` failures are also reconciled against actual mount
  state, preventing a failed attach command from leaking a volume.
* The in-process desktop controller now retains exactly one cross-thread daemon
  stop future. `lastWindowClosed` and `aboutToQuit` reuse that lifecycle instead
  of submitting new `CortexDaemon.stop()` wrappers while the background asyncio
  loop is returning from `run_until_complete()`.
* Qt quit is latched before any window closes, preventing the synchronous
  `lastWindowClosed` signal from re-entering the headless or user quit path.
  `aboutToQuit` waits for the original stop future and joins its owner thread
  within one shared 20-second budget. A loop that rejects submission has its
  unscheduled coroutine explicitly closed, eliminating both pending-task and
  never-awaited-coroutine teardown warnings.
* Regression tests cover transient-busy recovery, successful unmount despite a
  stale nonzero tool status, permanent forced-detach failure, and refusal to
  touch a mounted `CodeResources` fixture. Controller tests cover single stop
  submission, loop-close rejection, synchronous window-close re-entry, reuse of
  a completed stop, bounded owner-thread join, and idempotent `aboutToQuit`.
* The patched verifier completed three consecutive full passes against the
  existing signed, notarized, and stapled v0.3.6 arm64 DMG. Every pass mounted
  read-only, verified the deep signature and bundle contract, ran both frozen
  smoke paths including a version-matched healthy daemon, detached cleanly,
  and left no mounted image behind.
* The corrected source desktop completed a full isolated headless
  start/version-matched-health/SIGTERM/normal-exit exercise with zero residual
  HTTP/WebSocket listeners or processes and without pending-task,
  never-awaited-coroutine, shutdown-timeout, or startup-failure diagnostics.
* A freshly frozen, deep ad-hoc-signed v0.3.8 arm64 app then completed four
  consecutive mounted-DMG verification passes. Each pass returned healthy
  version 0.3.8, exited normally after SIGTERM, detached with status zero, and
  left no app process, listener, or verifier mount. Production Developer ID and
  notarization proof remains owned by the clean tagged release workflow.

### Release process

* v0.3.7 remains an immutable failed candidate tag for incident traceability;
  its GitHub Actions evidence is not rewritten or rerun as another release.
* v0.3.8 must independently pass the locked source gate, native arm64 and
  x86_64 signed/notarized/stapled packaged gates, provenance and checksum gates,
  real downloaded-DMG Finder install/open/quit/relaunch validation, independent
  manual evidence review, protected publication, and unauthenticated public
  redownload validation before it can be called released.

## [v0.3.7] — 2026-08-26

This patch closes the first-launch readiness defect found during the required
Finder exercise of the v0.3.6 candidate. The deterministic support algorithm,
weights, evidence gates, intervention authority, and privacy semantics are
unchanged.

### Fixed

* Camera authorization is no longer requested from the daemon's synchronous
  startup path. An unresolved macOS TCC prompt previously blocked the daemon
  loop for exactly 60 seconds, delaying HTTP, WebSocket, and graceful quit.
  Camera prompts remain explicit user gestures in onboarding or Settings.
* Core readiness is now independent of optional hardware. Durable storage,
  WebSocket, the bound HTTP server, recovery, and coordinators become ready
  before the supervised camera task begins; camera failure produces an honest
  stale-capture state while telemetry-first operation remains available.
* The desktop now displays `Starting…` until the daemon's real readiness
  boundary is crossed. It no longer reports `Connected` merely because a
  Python thread is alive.
* OpenCV enumeration/warmup and all MediaPipe create/inference/close calls run
  off the daemon event loop. MediaPipe operations share one owned worker so
  the Intel 0.10.21 TaskRunner and newer serial-dispatcher wheels have the same
  lifecycle guarantee. Camera open is cooperatively cancellable, stop always
  releases partial resources, and permission is checked before model loading.
* A camera grant observed live in onboarding or Settings now retries capture
  in-process. Both camera actions perform the native non-blocking request from
  the user's click without foregrounding another app over the first TCC prompt;
  System Settings is used only for the denied/restricted recovery path. A
  relaunch is no longer required after granting access.
* A daemon-thread startup failure is surfaced in the existing error UI and
  startup log instead of leaving a misleading connected dashboard.
* Development-mode shutdown now joins whichever lifecycle actually receives
  SIGINT/SIGTERM. The daemon and outer wrapper previously installed competing
  asyncio signal handlers, so one Ctrl+C could stop uvicorn while stranding the
  wrapper, WebSocket, camera, MediaPipe, and database until a forced kill.
  Signal-owned uvicorn completion is also classified as expected rather than a
  false critical-service crash.
* Added regression coverage for non-blocking unresolved TCC state, skipped
  OpenCV work without authority, cancellable camera opening, core readiness
  during pending capture, truthful desktop lifecycle state, single-shot live
  permission retry, single-worker MediaPipe ownership, and
  settings/onboarding permission behavior. The source runtime has also passed
  two consecutive authorized-camera start/health/single-signal-stop cycles,
  including MediaPipe release and zero residual listeners/processes.

### Release process

* v0.3.6 remains an unchanged, unpublished draft with its signed artifacts and
  complete validation evidence preserved for incident traceability.
* v0.3.7 must pass the dual-architecture source and packaged gates, then a real
  downloaded-DMG Finder install, ejected-volume launch, visible-window and
  version-matched health check, normal quit, relaunch, and orphan/port cleanup
  check before publication. After publication, the public unauthenticated DMG
  is downloaded and the host-architecture install/open/quit check is repeated.

## [v0.3.6] — 2026-08-26

This patch closes the packaged-startup failure found in the v0.3.5 candidate.
The deterministic support scoring rules, weights, evidence gates, intervention
authority, and privacy behavior are unchanged. The model metadata version is
`2.1.1` because its implementation-identity mechanism is now an explicit
generated contract rather than a runtime source-file read.

### Fixed

* The model registry no longer reads `rule_scorer.py` from the filesystem at
  application startup. PyInstaller imports Python modules from its embedded
  archive, so the source path represented by `__file__` was not a materialized
  file in Cortex.app. The resulting `FileNotFoundError` occurred before the Qt
  event loop, making the Dock icon bounce briefly and disappear.
* Deterministic support provenance is now generated from a canonical,
  path-independent manifest of the reviewed feature schema, registry, scorer,
  and inference boundary. The committed generated module works identically in
  source and frozen execution.
* Added repository-contract, CI, and pre-commit drift gates. Editing a hashed
  algorithm component without regenerating its identity now fails closed.
* PyInstaller now enters through a minimal standard-library bootstrap. It
  installs a bounded private log at `~/Library/Logs/Cortex/startup.log`, writes
  the latest full traceback to `last-startup-error.txt`, and presents an
  actionable fatal dialog instead of silently disappearing when startup fails.
* Startup stages are logged across storage, Qt, desktop-surface construction,
  daemon composition, daemon-thread start, and Qt event-loop readiness.
* Corrected an extra closing brace in every sensitivity-slider QSS rule and
  established the native macOS system font at the application boundary. The
  packaged verifier now rejects stylesheet parse failures and missing-font
  fallbacks instead of allowing visually degraded controls to ship.
* Bundled and startup-validated the Roman and italic Cormorant Garamond 4.001
  variable faces from a pinned Google Fonts commit, including their OFL 1.1
  license and source digests. The desktop mono token now prefers macOS-shipped
  Menlo instead of assuming the optional developer font SF Mono is installed.
* Declared the modern Continuity Camera device type in the app metadata. Cortex
  continues to prefer and re-verify the built-in Mac camera, while avoiding the
  deprecated AVFoundation compatibility path during device enumeration.
* The frozen resource smoke now constructs the real support registry, scorer,
  and inference boundary and verifies the generated identity. This directly
  covers the code path v0.3.5 omitted.
* Mounted-DMG verification now launches the complete packaged app in an
  isolated HOME, forces camera-unavailable degradation, waits for a healthy
  version-matched HTTP service graph containing the support registry, and then
  verifies bounded process termination. Resource presence alone can no longer
  qualify a DMG.
* Installation guidance now explicitly requires replacing an older copy in
  `/Applications`, ejecting the DMG, and launching the installed copy, avoiding
  ambiguity between a stale Dock item and a newly downloaded mounted app.

### Release process

* v0.3.5 is retained unchanged as a quarantined draft candidate with its
  artifacts and evidence preserved for incident traceability. It must not be
  republished or have assets replaced.
* v0.3.6 requires both architecture release jobs, signing, Apple acceptance,
  stapling, Gatekeeper assessment, frozen resource/composition smoke, packaged
  health/termination probe, and a clean-profile Finder download/install/open
  exercise before publication.

## [v0.3.5] — 2026-08-26

This patch preserves clean-checkout release provenance while the macOS builder
stages its key-free bundled environment. It contains no sensing or inference-
algorithm, authority, privacy, or interaction-policy change from v0.3.0.

### Fixed

* The scrubbed environment that PyInstaller consumes is now created in the
  runner temporary directory rather than as an untracked `.env.bundled` file
  inside the checkout. The ignored `.env` build input remains the only
  temporary repository-path projection and is removed by the existing exit
  cleanup.
* A developer's original `.env`, when present, is also backed up outside the
  checkout. Production evidence generation can therefore require a genuinely
  clean tree before exit cleanup without ignoring or special-casing any
  build-created provenance input.
* Added a release-tooling contract that rejects repository-local scrubbed or
  backup environment paths and keeps the fail-closed `--require-clean` gate.
* Mounted deep signature verification now has a command-specific, bounded
  five-minute budget. The generic 60-second subprocess limit was insufficient
  for the thousands of nested members in the Intel app on hosted runners and
  incorrectly reported a timeout after signing, notarization, and stapling had
  all succeeded.

### Release process

* The immutable v0.3.4 tag is retained as an artifact-free candidate. Its
  arm64 DMG was signed, accepted by Apple, stapled, accepted by Gatekeeper, and
  passed mounted frozen-artifact verification before provenance correctly
  rejected the still-present untracked `.env.bundled` staging file. Its Intel
  DMG was signed, accepted, and stapled before mounted deep signature
  verification exceeded the generic 60-second command budget. v0.3.5
  supersedes both failures; no v0.3.4 tag or artifact is replaced.

## [v0.3.4] — 2026-08-25

This patch signs and verifies the outer macOS disk-image container before
notarization. It contains no sensing or inference-algorithm, authority,
privacy, or interaction-policy change from v0.3.0.

### Fixed

* The production builder now signs the finished DMG with the Developer ID
  Application identity, a secure Apple timestamp, and the stable
  `com.cortex.daemon.dmg` identifier before submitting that exact artifact to
  Apple. This implements Apple's inside-out container-signing guidance and
  gives Gatekeeper a usable primary signature for the disk image itself.
* DMG signature verification and signature metadata are captured before
  notarization. The mounted-artifact verifier independently checks the outer
  signature again after stapling, before ticket validation and Gatekeeper
  assessment.
* Added a release-tooling ordering contract that requires DMG integrity
  verification, production-only outer signing, secure timestamping, a stable
  identifier, signature verification, and only then notary submission.
* Release guidance now makes the outer signature an explicit producer and
  consumer invariant, including standalone `codesign` verification commands.

### Release process

* The immutable v0.3.3 tag is retained as the artifact-free candidate whose
  arm64 and Intel DMGs were independently signed at the app layer, accepted by
  Apple, stapled, and then rejected by the final Gatekeeper DMG assessment with
  `source=no usable signature`. v0.3.4 supersedes it.

## [v0.3.3] — 2026-08-25

This patch makes the post-notarization bundle scanner distinguish genuine
secrets from official provider fixtures and opaque native-library bytes, and
makes receipt acknowledgement ordering explicit. It contains no sensing or
inference-algorithm, authority, privacy, or interaction-policy change from
v0.3.0.

### Fixed

* Generic credential signatures now run only against UTF-8/text-like bundle
  members. Exact sensitive build-environment values and non-generic personal
  roots remain byte-scanned in every member, including native binaries.
* Complete private keys require a base64 PEM payload and matching footer,
  including compact PKCS#8 and encrypted-key forms; parser marker strings
  embedded by TLS libraries no longer count as keys.
* AWS access-key IDs ending in the documented `EXAMPLE` fixture suffix and
  same-named SDK constants/parameters no longer count as credentials. Real AWS
  secret assignments retain length and alphabet validation.
* The macOS bundle now collects only immutable `*.sql` migration resources,
  preventing ignored local bytecode caches and their absolute builder paths
  from entering an otherwise clean distributable.
* Browser transaction-state handling now awaits durable receipt-outbox
  acknowledgement before settling and broadcasting the acknowledged state.
  Observers of that state can no longer see receipts that the daemon has
  already acknowledged.
* The WebSocket test transport exposes an awaitable delivery boundary, and the
  exact intervention apply/restore suite now synchronizes on handler
  completion instead of fixed-duration sleeps. Negative mutation assertions
  therefore execute after rejection has finished, not before a delayed effect.
* Added a release-failure corpus covering boto3/botocore example IDs, native
  crypto/parser literals, random opaque bytes, complete text credentials,
  exact secrets inside binaries, boundary-spanning tokens, local paths, and
  unreadable files. The scanner also completes with zero findings across the
  full locked Python `site-packages` tree.

### Release process

* The immutable v0.3.2 tag is retained as the artifact-free candidate whose
  arm64 DMG was signed, accepted by Apple, and stapled before third-party
  fixtures triggered the fail-closed scanner. v0.3.3 supersedes it.

## [v0.3.2] — 2026-08-25

This patch makes post-notarization bundle scanning distinguish complete
credentials and non-generic local build paths from redaction rules and
third-party debug metadata. It contains no runtime algorithm, authority,
privacy, or interaction-policy change from v0.3.0.

### Fixed

* Replaced prefix-only secret matching with bounded, high-confidence rules for
  Anthropic/OpenAI keys, permanent and temporary AWS credentials, private
  keys, current GitHub token families, and current Slack token families. The
  scanner continues to detect matches split across streaming read boundaries
  and now fails closed if a bundle member cannot be read.
* Scoped personal-path detection to the actual non-generic home roots involved
  in a build. Generic GitHub runner paths and dependency metadata no longer
  fail a release merely because they contain `/Users/` or `/home/`.
* Added regression cases for complete credentials, boundary-split keys,
  explicit personal build roots, the browser's own `sk-ant-` redaction regex,
  and generic runner debug paths.

### Release process

* The immutable v0.3.1 tag is retained as the artifact-free candidate that
  reached successful signing, Apple notarization, and stapling before the
  over-broad scanner rejected upstream metadata. v0.3.2 supersedes it.

## [v0.3.1] — 2026-08-25

This patch preserves the exact Node toolchain selected by the release runner.
It contains no runtime algorithm, authority, privacy, or interaction-policy
change from v0.3.0.

### Fixed

* The macOS builder now appends Homebrew locations as GUI-launch fallbacks
  instead of prepending them. The previous order could replace the repository's
  pinned `actions/setup-node` binary with a different preinstalled runner
  version after all pre-release gates had passed.
* Added a release-tooling regression contract that rejects reintroducing the
  precedence inversion.

### Release process

* The immutable v0.3.0 tag is retained as the failed, artifact-free candidate
  that exposed this packaging defect. v0.3.1 supersedes it as the first binary
  release candidate for the reviewed v0.3 line.

## [v0.3.0] — 2026-08-25

This minor release rebuilds Cortex's safety-critical path around truthful
observations, conservative support inference, explicit user authority, durable
recovery, and a traceable dual-architecture macOS release. It remains an alpha
research prototype: physiological outputs are quality-gated estimates, and the
support state is not a medical diagnosis or a calibrated probability.

### Added

* **Canonical observation and time contracts.** Typed envelopes carry wall and
  monotonic clocks, sequence identity, provenance, quality, missingness, and
  reason codes across capture, fusion, inference, transports, and storage.
* **Evidence-aware sensing.** Capture continuity, face-loss invalidation,
  elapsed-time kinematics, continuous rPPG beat tracking, IBI/HRV eligibility,
  low-frequency respiration estimation, posture evidence, and calibration now
  share explicit quality and publication policies.
* **Conservative support inference.** Missing or stale channels reduce evidence
  instead of silently biasing the result toward FLOW. Published support states
  expose evidence coverage and abstain or degrade when inputs cannot justify a
  stronger claim.
* **Transactional intervention authority.** Immutable action manifests,
  proposal-only presentation, exact authorization records, per-effect receipts,
  postcondition checks, and idempotent restore make workspace mutations
  inspectable and recoverable across disconnects and restarts.
* **Transactional local persistence.** Versioned SQLite migrations, durable
  intent/effect/recovery records, startup reconciliation, retention controls,
  scoped export, and guarded deletion replace fragmented attribution files.
* **Policy and evaluation lifecycle.** One decision maps to at most one durable
  outcome; the no-action arm is explicit; safeguards remain outside learned
  choice; observational summaries no longer overclaim causal identification.
* **Privacy context broker.** Browser/editor context is minimized by purpose,
  consent, origin, age, and field; optional access revocation clears stored
  content; planner inputs expose provenance without transferring raw page or
  code bodies by default.
* **Application architecture.** A shared application kernel, coordinators,
  typed events, runtime-data ownership, and supervised task lifecycle reduce
  transport duplication and decompose the former daemon, desktop, browser, and
  editor orchestrators.
* **Refined interaction surfaces.** Desktop privacy controls, context previews,
  truthful degraded/empty states, accessible dialogs and focus behavior,
  restrained reduced-motion-aware transitions, contrast contracts, and
  transactional browser/editor prompts align UI feedback with actual authority.
* **Traceable release pipeline.** Locked arm64 and Intel builders now require
  Developer ID signing, Apple notarization/stapling, installed-artifact smoke
  checks, architecture-specific dependency audits, SBOMs, checksums, GitHub
  provenance attestations, and complete independent real-device evidence before
  a draft may become public.

### Changed

* Runtime schemas are generated from the Pydantic boundary and dispatch sites
  use exhaustive message catalogs; configuration, version, design-token, link,
  action-pin, and CI/release-parity contracts are enforced in the main gate.
* Browser and VS Code intervention adapters now stage, apply, acknowledge, and
  restore effects through the same transaction semantics as the daemon.
* The macOS package builds architecture-specific DMGs from one reviewed source
  wheel, embeds verified browser/editor artifacts, scans for secrets and local
  paths, and emits machine-readable release evidence.
* Release notarization accepts exactly one complete credential set: an App
  Store Connect API key or an Apple ID with app-specific password. Partial or
  mixed credentials fail closed before keychain creation.

### Security

* Capability authentication, bounded sequencing, manifest validation, least-
  authority execution, privacy revocation, secret scanning, and durable restore
  recovery are enforced at the daemon/browser/editor trust boundaries.
* macOS Intel remains pinned to the final compatible MediaPipe/NumPy branch.
  Its reviewed Protobuf exception is narrowly scoped, continuously audited, and
  expires on 2026-09-22; the excluded parser boundary is rejected in production
  source by a repository contract.

### Fixed

* Corrected clock-epoch mixing, synthetic valid data after face loss,
  duplicated overlapping-window beats, incomplete IBI validation, unreachable
  low-rate respiration logic, nominal-frame kinematics, and parallel
  lower-fidelity calibration paths.
* Removed silent consent downgrade execution, mutation-before-presentation,
  non-durable restore, ambiguous no-action behavior, dead classifier/adaptation
  paths, and shutdown/task ownership gaps that could leave unresolved work.

## [v0.2.2] — 2026-06-23

Patch release closing a full multi-phase production audit: real,
test-backed fixes for latent correctness, contract, and pipeline gaps
found by walking every backend module, frontend surface, data pipeline,
and API contract. No behavioural feature was removed; every fix makes a
claimed feature actually work from real input.

### Fixed

* **Signal-quality staleness was dead code.** Feature fusion stamped the
  physio/kinematics channels with a wall-clock (`time.time()`) epoch but
  compared it against a `time.monotonic()` clock at fuse time, so the
  staleness penalty could never engage. All fusion-staleness stamps are
  now monotonic.
* **Session-report rollups were fabricated.** The four `SessionReport`
  producers (intervention triggered/accepted counters, activity and
  distraction recorders) had zero call sites, so chronotype trends fell
  back to a crude HYPER proxy and task-patterns were always empty. They
  are now wired to the real intervention-deliver / engage / activity-sync
  paths.
* **Consent-ladder lost-write race.** Lazy load now runs under the lock
  and flips its loaded flag only after the awaited store read, so a
  concurrent approval can no longer be clobbered by a stale read.
* **Redis loss mid-session.** The store now degrades to its in-memory
  fallback (and flips `degraded`) on a runtime Redis failure, not only at
  connect time.
* **Atomic writes** use a unique temp file so concurrent writers can no
  longer interleave and corrupt the destination.
* **`daily_cost_budget_usd = 0`** ("unlimited") now keeps recording spend
  and simply never fires the kill-switch, instead of raising and silently
  disabling the entire cost tracker.
* **Intervention failures were invisible.** `INTERVENTION_FAILED` (every
  workspace mutation failed) is now surfaced on every surface — desktop
  toast, WS-mode bridge, and a browser-popup error banner; the apply CTA
  is disabled while it is set. `INTERVENTION_PROMPT` now syncs to the
  popup, and the `start_timer` overlay action drives a real countdown
  instead of doing nothing.
* **Screen-share safety.** Always-on-top intervention overlays are
  suppressed while the display is being captured or mirrored
  (`CGDisplayIsCaptured` / `CGDisplayIsInMirrorSet`), and the overlay now
  appears on the screen under the cursor on multi-monitor setups.
* **Contract drift.** The WebSocket cost frame now carries the same
  token/model keys as `GET /api/cost`; the no-handler trends frame sends a
  schema-valid object; schedule-failure paths emit a valid error literal;
  and several payload docstrings were realigned to their producers.

### Removed / housekeeping

* Pruned advertised LeetCode capabilities to the ones the intervention
  matrix can actually emit; removed a dead schema-versioning helper and an
  orphaned, drifted top-level `tests/` directory.
* `make typecheck` now runs `--strict` and `make test` mirrors CI exactly;
  the CI ↔ release parity guard also compares the lint step.

## [v0.2.1] — 2026-05-19

The v0.2.x series replaces the v0.1.x release with an
architectural-grade rewrite of the LLM stack, a project-wide
adversarial audit (56 of 56 findings closed across two sessions plus
two Architectural Debts), and the first user-facing polish layer. This
tag is the snapshot ready for portfolio review.

### Highlights since v0.1.0

* **Anthropic SDK migration.** Cortex now talks to Claude exclusively
  through the Anthropic SDK with three pluggable transports —
  AWS Bedrock (default), GCP Vertex AI, and the direct Anthropic API
  — selected by a single `CORTEX_LLM__PROVIDER` env var and mirrored
  into `ANTHROPIC_PROVIDER` at startup. Legacy `CORTEX_LLM__MODE`
  values map to the rule-based fallback rather than raising, so
  0.1.x `.env` files boot cleanly. Logical model tiers (`sonnet-4-6`,
  `haiku-4-5`, `opus-4-7`) resolve to provider-specific IDs at call
  time. Removed: Azure OpenAI, self-hosted Qwen, local Ollama clients.
* **Debt-1 — Schema codegen drift gate.** Pydantic models in
  `cortex/libs/schemas/` are the single source of truth for the
  daemon ↔ browser-extension wire format; `cortex/scripts/generate_ts_schemas.py`
  emits `cortex/apps/browser_extension/types/generated/cortex_schemas.d.ts`
  with an `AUTOGENERATED — DO NOT EDIT BY HAND` header. Both the
  pre-commit hook and the `schema-codegen-check` CI job reject any
  drift. Six findings (F42–F45 family) collapse into a class of bug
  that's now structurally impossible.
* **Debt-2 — Capability-token auth.** Every mutating HTTP route now
  requires `Authorization: Bearer <token>` (with the legacy
  `X-Cortex-Auth-Token` header still accepted as a fallback) and the
  WebSocket connection opens with an `AUTH` handshake before
  `IDENTIFY`; pre-AUTH frames close with code 1011. The 256-bit token
  lives at `~/Library/Application Support/Cortex/auth.token`
  (`0600`) and is rotatable from the desktop Settings UI. `SHUTDOWN`
  payloads carry a defence-in-depth inline token check.
* **F19 — End-to-end correlation IDs.** Every mutating request is
  stamped with a UUID surfaced as `X-Cortex-Request-ID` on responses
  and injected into structured logs via `structlog.contextvars`. The
  dashboard error toast quotes the cid back so users can copy it
  into a support ticket.
* **Phase I — Performance work.** Capture loop sub-samples MediaPipe;
  parallel WS broadcast with a hard budget; lazy mediapipe + keyring
  imports for sub-2s startup; content-script-only LeetCode observer.
* **Phase J — User-facing polish.** Onboarding now detects Continuity
  Cameras and surfaces a "Why we need this" expander on every card;
  daemon errors raise a top-bar toast with cid quote-back; empty
  states for both biometrics and advanced tabs; overlay micro-
  interactions (scale-in + fade-in) that honour the macOS Reduce
  Motion accessibility preference; a11y sweep with explicit focus
  policy + accessible names on previously-overlooked surfaces.

### Engineering signals shipped this series

* 56 of 56 Ledger findings closed (`audit/findings.md` +
  `audit/execution-log.md`).
* CI matrix expanded to four required gates: schema-codegen drift,
  ruff + mypy strict + pytest, eval-regression baseline (synthetic-
  trace replay with 3 % relative tolerance), and explicit dependency
  hygiene via dependabot.
* 124 pytest files, 1,334 test functions, 17 vitest specs.
* Atomic-write discipline retrofitted onto every persisted artifact
  (handover snapshots, causal reports, project config, ML
  classifier, cost ledger, session recorder) so SIGKILL or disk-full
  no longer truncates state.
* Multi-layer kill chain (WS → HTTP → native-msg → SIGTERM →
  SIGKILL) documented and regression-tested for the stop button.
* Open-source meta layer added: `LICENSE` (MIT, Steven Wang),
  `NOTICE` (third-party attribution incl. MediaPipe FaceLandmarker),
  `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`,
  `SUPPORT.md`, `.github/ISSUE_TEMPLATE/*`,
  `.github/PULL_REQUEST_TEMPLATE.md`, `.github/dependabot.yml`,
  `Makefile`, `.editorconfig`. README restructured for portfolio
  readability.

### Phase J — user-facing polish

This release closes the audit's user-facing polish layer that sits on
top of the foundational fixes (Phase A through Phase H). The
hostile auditor wouldn't flag any of it; a real first-time user would
notice all of it.

### Added

* **Onboarding refinement.** The first-run wizard now (a) detects a
  paired iPhone / iPad Continuity Camera and surfaces an inline "we
  will skip your iPhone camera" callout on the Camera card, and (b)
  renders a "Why we need this" expand-on-click chevron on every card
  with rationale copy explaining where the data lives (e.g. "video
  stream never leaves your Mac", "Bedrock token stays in the macOS
  Keychain"). Expander buttons carry accessible names so VoiceOver
  announces them semantically.
* **Top-bar error toast with cid quote-back.** Daemon errors now
  surface in a dashboard top-bar toast that shows the F19 correlation
  id (rendered in the mono font as `ref: <cid>`) selectable so the
  user can copy it into a support ticket. Auto-dismisses after 8 s; a
  manual close button is always available. Hooked to a new
  `DaemonBridge.error_occurred(str, str, str)` Signal so any daemon
  callback that has a correlation context bound can surface a toast.
* **Empty states.** Before the first capture frame arrives, both the
  consumer biometrics card ("Start a session to see your
  biometrics.") and the developer-debug advanced tab ("Start a
  session to populate signal quality, heart-rate trace, and state
  scores.") render explicit empty-state placeholders. The flag is
  sticky — a transient WS disconnect does not collapse the UI back to
  an empty state because the cached numerics are more useful than a
  placeholder.
* **Overlay micro-interactions.** The intervention overlay plays a
  subtle scale-in (250 ms, OutCubic) on the headline and a fade-in
  (180 ms, InOutSine) on the causal-explanation row when the overlay
  appears. The two read as one continuous motion (the fade starts
  exactly when the headline tween finishes). Strictly purposeful: the
  dismiss button and micro-step checkboxes are not animated; the
  breathing pacer keeps its existing rhythm.
* **Reduce Motion support.** `mac_native.prefers_reduced_motion`
  consults `NSWorkspace.accessibilityDisplayShouldReduceMotion`; when
  the user has the System Settings → Accessibility → Display → Reduce
  motion preference enabled, the overlay's tweens are skipped and the
  end state is applied directly.
* **A11y sweep on remaining surfaces.** Segmented-control tab buttons,
  the dashboard Connect / Stop buttons, the connections-panel back
  button, and every `_primary_button` on the connections panel now
  carry `setFocusPolicy(Qt.StrongFocus)` so they participate in the
  keyboard tab cycle on every Qt build (macOS Qt sometimes inherits
  `WheelFocus` which silently excludes a button from tabbing).
  Segmented-control buttons gain explicit accessible names + a
  descriptive long-form description for VoiceOver.

### Known limitations (residual a11y, intentionally deferred)

These are documented here so a future polish pass (or the v0.3 audit)
can pick them up; they did not block the Phase J close-out.

* **VoiceOver rotor item announcement on the biometrics numerics
  (P3).** The Cormorant numerics (BPM / HRV / BLK) are decorative font
  glyphs; VoiceOver reads them as raw text. A future commit could wrap
  each numeric in a `QAccessibleWidget` subclass that surfaces a
  semantic "62 beats per minute" string for screen readers. The
  current behaviour is not WCAG-failing — the labels above the
  numerics provide context — but it is not as rich as the visual
  affordance.
* **High-contrast mode (P2).** Cortex respects the system light/dark
  appearance but does not yet honour the macOS Increase Contrast
  accessibility preference. Under increased contrast, the warm
  greyscale label tints would benefit from a flatter palette. The
  token registry is already structured to support a third tier
  (`SEMANTIC_HIGH_CONTRAST`), so the work is plumbing rather than
  design.
* **Live-region announcements on state transitions (P3).** When
  Cortex detects an overwhelm transition, VoiceOver does not announce
  the new state — the dashboard's state pill updates but is not
  registered as a live region. A future commit should
  `setAccessibleRole(QAccessible.Role.StaticText)` on the state pill
  and emit `QAccessibleEvent.UpdateContents` on every state change.
* **Reduce Motion on non-overlay surfaces (P3).** The Phase J pass
  honours Reduce Motion on the overlay tweens only. The dashboard's
  HR-trace plot, the breathing pacer, the focus-ring transitions, and
  the connections-panel status pill colour transitions are not yet
  gated by `prefers_reduced_motion`. They are all small (≤ 200 ms,
  easing curves) and below the typical perceptual threshold for
  motion sensitivity, but a thorough Reduce Motion pass would gate
  them too.

### Verification

```bash
QT_QPA_PLATFORM=offscreen pytest \
    cortex/tests/unit/test_dashboard_toast.py \
    cortex/tests/unit/test_dashboard_empty_state.py \
    cortex/tests/unit/test_onboarding_hints.py \
    cortex/tests/unit/test_overlay_animation.py -q
# 26 passed
```

Manual QA: start daemon, open onboarding, click each "Why?" chevron,
confirm rationale appears. Plug in an iPhone, reopen onboarding, see
the Continuity callout on the Camera card. Trigger an overlay, watch
the headline scale-in then the causal row fade-in. Toggle System
Settings → Accessibility → Display → Reduce motion, trigger again,
confirm both elements appear without tweens.

---

The pre-Phase-J audit work (Phase A through Phase H) is tracked in
`audit/findings.md` (the 56-finding ledger) and
`audit/execution-log.md` (the per-commit log). This CHANGELOG starts
with Phase J because that is the release boundary at which the audit
closes out.
